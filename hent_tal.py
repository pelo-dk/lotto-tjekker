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

        # Aflæs kun isolerede tal-elementer (kugler), ikke lange sætninger
        kugle_tal = page.evaluate("""() => {
            const result = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const txt = node.textContent.trim();
                if (/^([1-9]|[12]\\d|3[0-6])$/.test(txt)) {
                    const parentText = node.parentElement ? node.parentElement.innerText.trim() : txt;
                    if (parentText === txt) {
                        result.push(parseInt(txt, 10));
                    }
                }
            }
            return result;
        }""")

        browser.close()

    uge_match = re.search(r"UGE\s*(\d+)", tekst, re.IGNORECASE)
    uge = int(uge_match.group(1)) if uge_match else datetime.now().isocalendar()[1]

    dato_match = re.search(r"LØRDAG\s*(\d+\.\s*[A-ZÆØÅ]+)", tekst, re.IGNORECASE)
    dato = dato_match.group(1).title() if dato_match else datetime.now().strftime("%d. %B")
    aar = datetime.now().year

    # Find de første 8 kugler der udgør 7 unikke stigende vindertal + 1 tillægstal
    vindertal = None
    tillaegstal = None
    for i in range(len(kugle_tal) - 7):
        kandidat = kugle_tal[i:i + 7]
        ekstra = kugle_tal[i + 7]
        if len(set(kandidat)) == 7 and kandidat == sorted(kandidat) and ekstra not in kandidat:
            vindertal = kandidat
            tillaegstal = ekstra
            break

    if not vindertal:
        raise ValueError(f"Kunne ikke finde 7 stigende vindertal + tillægstal i: {kugle_tal[:30]}")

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
