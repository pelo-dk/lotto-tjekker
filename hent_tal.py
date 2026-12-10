import json
import re
from datetime import datetime
from playwright.sync_api import sync_playwright

JSON_FIL = "vindertal.json"
URL = "https://danskespil.dk/lotto/vindertal"


def hent_lotto_data():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="da-DK")
        page.goto(URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(3000)

        try:
            afvis_knap = page.locator("button:has-text('Afvis'), button:has-text('Kun nødvendige')").first
            if afvis_knap.is_visible(timeout=2000):
                afvis_knap.click()
                page.wait_for_timeout(1000)
        except Exception:
            pass

        tekst = page.inner_text("body")

        # Find kugler/tal tæt på 'Vindertal' og undgå kalender/menuer/knapper
        kandidat_tal = page.evaluate("""() => {
            const isHiddenOrNav = (el) => {
                while (el) {
                    const tag = (el.tagName || '').toLowerCase();
                    if (['nav', 'header', 'footer', 'button', 'select', 'table'].includes(tag)) {
                        return true;
                    }
                    const role = (el.getAttribute && el.getAttribute('role')) || '';
                    if (['navigation', 'button', 'menuitem', 'tab', 'listbox'].includes(role)) {
                        return true;
                    }
                    el = el.parentElement;
                }
                return false;
            };

            const nums = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const txt = node.textContent.trim();
                if (/^([1-9]|[12]\\d|3[0-6])$/.test(txt)) {
                    const el = node.parentElement;
                    if (el && !isHiddenOrNav(el)) {
                        const rect = el.getBoundingClientRect();
                        if (rect.width > 0 && rect.height > 0 && rect.top > 120) {
                            nums.push({
                                val: parseInt(txt, 10),
                                top: Math.round(rect.top),
                                left: Math.round(rect.left)
                            });
                        }
                    }
                }
            }
            return nums;
        }""")

        browser.close()

    uge_match = re.search(r"\bUGE\s*(\d{1,2})\b", tekst, re.IGNORECASE)
    uge = int(uge_match.group(1)) if uge_match else datetime.now().isocalendar()[1]

    dato_match = re.search(r"\bLØRDAG\s*(\d{1,2}\.\s*[A-ZÆØÅa-zæøå]+)", tekst, re.IGNORECASE)
    dato = dato_match.group(1).lower() if dato_match else datetime.now().strftime("%d. %B")
    aar = datetime.now().year

    vindertal = None
    tillaegstal = None

    # Prøv at finde 7 unikke tal på samme vandrette linje (inden for 25 px i højde) + et efterfølgende tillægstal
    for i in range(len(kandidat_tal)):
        gruppe = [kandidat_tal[i]]
        for j in range(i + 1, len(kandidat_tal)):
            if abs(kandidat_tal[j]["top"] - kandidat_tal[i]["top"]) <= 25:
                if kandidat_tal[j]["val"] not in [x["val"] for x in gruppe]:
                    gruppe.append(kandidat_tal[j])
            if len(gruppe) == 7:
                # Find næste unikke tal efter gruppen som tillægstal
                for k in range(j + 1, len(kandidat_tal)):
                    ekstra_val = kandidat_tal[k]["val"]
                    if ekstra_val not in [x["val"] for x in gruppe]:
                        vindertal = sorted([x["val"] for x in gruppe])
                        tillaegstal = ekstra_val
                        break
                break
        if vindertal is not None:
            break

    # Fallback: hvis tallene ikke ligger på én vandret linje, tag første 8 unikke tal fra listen
    if vindertal is None:
        unikke = []
        for item in kandidat_tal:
            if item["val"] not in unikke:
                unikke.append(item["val"])
            if len(unikke) == 8:
                break
        if len(unikke) < 8:
            raise ValueError(f"Fandt kun {len(unikke)} unikke tal: {unikke}")
        vindertal = sorted(unikke[:7])
        tillaegstal = unikke[7]

    def find_gevinst(label):
        m = re.search(rf"{label}.*?([\d\.]+)\s*kr\.", tekst, re.DOTALL | re.IGNORECASE)
        return int(m.group(1).replace(".", "")) if m else 0

    return {
        "uge": uge,
        "aar": aar,
        "dato": f"{dato} {aar}",
        "vindertal": vindertal,
        "tillaegstal": tillaegstal,
        "gevinster": {
            "7": find_gevinst(r"7 rigtige"),
            "6+1": find_gevinst(r"6 rigtige \+ tillægstal"),
            "6": find_gevinst(r"6 rigtige(?!\s*\+)"),
            "5": find_gevinst(r"5 rigtige"),
            "4": find_gevinst(r"4 rigtige"),
        },
    }


def opdater_json():
    ny_traekning = hent_lotto_data()
    print("Hentet trækning:", ny_traekning)

    try:
        with open(JSON_FIL, "r", encoding="utf-8") as f:
            historik = json.load(f)
    except FileNotFoundError:
        historik = []

    historik = [
        h for h in historik
        if not (h.get("uge") == ny_traekning["uge"] and h.get("aar") == ny_traekning["aar"])
    ]
    historik.insert(0, ny_traekning)
    historik.sort(key=lambda x: (x["aar"], x["uge"]), reverse=True)

    with open(JSON_FIL, "w", encoding="utf-8") as f:
        json.dump(historik, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    opdater_json()
