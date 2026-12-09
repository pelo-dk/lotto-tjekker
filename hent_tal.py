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

        # Afvis evt. cookie-banner hvis det dækker siden
        try:
            afvis_knap = page.locator("button:has-text('Afvis'), button:has-text('Kun nødvendige')").first
            if afvis_knap.is_visible(timeout=2000):
                afvis_knap.click()
                page.wait_for_timeout(1000)
        except Exception:
            pass

        tekst = page.inner_text("body")
        browser.close()

    # Find ugenummer og dato
    uge_match = re.search(r"UGE\s*(\d+)", tekst, re.IGNORECASE)
    uge = int(uge_match.group(1)) if uge_match else datetime.now().isocalendar()[1]

    dato_match = re.search(r"LØRDAG\s*(\d+\.\s*[A-ZÆØÅ]+)", tekst, re.IGNORECASE)
    dato = dato_match.group(1).title() if dato_match else datetime.now().strftime("%d. %B %Y")
    aar = datetime.now().year

    # Find vindertal og tillægstal mellem "Vindertal" og "ANTAL RIGTIGE"
    tal_sektion = re.search(r"Vindertal(.*?)ANTAL RIGTIGE", tekst, re.DOTALL | re.IGNORECASE)
    if not tal_sektion:
        raise ValueError("Kunne ikke finde vindertal-sektionen på siden.")

    alle_tal = [int(t) for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", tal_sektion.group(1))]
    if len(alle_tal) < 8:
        raise ValueError(f"Fandt kun {len(alle_tal)} tal: {alle_tal}")

    vindertal = sorted(alle_tal[:7])
    tillaegstal = alle_tal[7]

    # Find gevinstbeløb
    def find_gevinst(label):
        m = re.search(rf"{label}.*?([\d\.]+)\s*kr\.", tekst, re.DOTALL | re.IGNORECASE)
        if m:
            return int(m.group(1).replace(".", ""))
        return 0

    gevinster = {
        "7": find_gevinst(r"7 rigtige"),
        "6+1": find_gevinst(r"6 rigtige \+ tillægstal"),
        "6": find_gevinst(r"6 rigtige(?!\s*\+)"),
        "5": find_gevinst(r"5 rigtige"),
        "4": find_gevinst(r"4 rigtige")
    }

    return {
        "uge": uge,
        "aar": aar,
        "dato": f"{dato} {aar}",
        "vindertal": vindertal,
        "tillaegstal": tillaegstal,
        "gevinster": gevinster
    }

def opdater_json():
    ny_traekning = hent_lotto_data()
    print("Hentet trækning:", ny_traekning)

    try:
        with open(JSON_FIL, "r", encoding="utf-8") as f:
            historik = json.load(f)
    except FileNotFoundError:
        historik = []

    # Undgå dubletter for samme uge og år
    historik = [
        h for h in historik
        if not (h.get("uge") == ny_traekning["uge"] and h.get("aar") == ny_traekning["aar"])
    ]
    historik.insert(0, ny_traekning)

    # Behold de seneste 26 uger (et halvt år)
    historik = historik[:26]

    with open(JSON_FIL, "w", encoding="utf-8") as f:
        json.dump(historik, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    opdater_json()
