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
        page.wait_for_timeout(4000)

        try:
            afvis_knap = page.locator("button:has-text('Afvis'), button:has-text('Kun nødvendige')").first
            if afvis_knap.is_visible(timeout=2000):
                afvis_knap.click()
                page.wait_for_timeout(1000)
        except Exception:
            pass

        tekst = page.inner_text("body")

        kugler = page.evaluate("""() => {
            const out = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const txt = node.textContent.trim();
                if (/^([1-9]|[12]\\d|3[0-6])$/.test(txt)) {
                    const el = node.parentElement;
                    if (!el) continue;
                    const r = el.getBoundingClientRect();
                    const st = window.getComputedStyle(el);
                    if (st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0) {
                        out.push({
                            val: parseInt(txt, 10),
                            top: Math.round(r.top),
                            left: Math.round(r.left),
                            tag: el.tagName.toLowerCase()
                        });
                    }
                }
            }
            return out;
        }""")

        browser.close()

    print("Første 40 synlige 1-36 tal på siden:", [(k["val"], k["top"], k["left"]) for k in kugler[:40]])

    uge_match = re.search(r"\bUGE\s*(\d{1,2})\b", tekst, re.IGNORECASE)
    uge = int(uge_match.group(1)) if uge_match else datetime.now().isocalendar()[1]

    dato_match = re.search(r"\bLØRDAG\s*(\d{1,2}\.\s*[A-ZÆØÅa-zæøå]+)", tekst, re.IGNORECASE)
    dato = dato_match.group(1).lower() if dato_match else datetime.now().strftime("%d. %B")
    aar = datetime.now().year

    # Find teksten efter 'Vindertal' og før 'Tillægstal' / 'ANTAL RIGTIGE'
    v_slice = re.search(r"Vindertal(.*?)(?:Tillægstal|ANTAL RIGTIGE)", tekst, re.DOTALL | re.IGNORECASE)
    t_slice = re.search(r"Tillægstal(.*?)(?:ANTAL RIGTIGE|Joker|$)", tekst, re.DOTALL | re.IGNORECASE)

    vindertal = None
    tillaegstal = None

    if v_slice:
        v_tal = []
        for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", v_slice.group(1)):
            n = int(t)
            if n not in v_tal:
                v_tal.append(n)
            if len(v_tal) == 7:
                break
        if len(v_tal) == 7:
            vindertal = sorted(v_tal)

    if t_slice and vindertal:
        for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", t_slice.group(1)):
            n = int(t)
            if n not in vindertal:
                tillaegstal = n
                break

    if not vindertal or tillaegstal is None:
        raise ValueError(
            f"Kunne ikke finde 7 vindertal + tillægstal. fundet_vindertal={vindertal}, tillaeg={tillaegstal}"
        )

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
