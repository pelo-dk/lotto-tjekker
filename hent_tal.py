import json
import re
from playwright.sync_api import sync_playwright

JSON_FIL = "vindertal.json"
ARKIV_URL = "https://danskelotto.com/lotto/vindertal/arkiv-2026"
AAR = 2026


def hent_arkiv_2026():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="da-DK")
        page.goto(ARKIV_URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(4000)

        try:
            afvis_knap = page.locator("button:has-text('Afvis'), button:has-text('Kun nødvendige'), button:has-text('Accept'), button:has-text('Reject')").first
            if afvis_knap.is_visible(timeout=2000):
                afvis_knap.click()
                page.wait_for_timeout(1000)
        except Exception:
            pass

        tekst = page.inner_text("body")
        browser.close()

    # Udskriv et kort uddrag af teksten i loggen, så vi kan se hvordan uger og tal er formateret
    linjer = [l.strip() for l in tekst.splitlines() if l.strip()]
    print(f"Antal tekstlinjer på arkivsiden: {len(linjer)}")
    for l in linjer[:45]:
        print("  LINJE:", l)

    # Prøv at finde blokke omkring "Uge: XX/2026" eller "Uge XX"
    fundne = []
    for idx, linje in enumerate(linjer):
        m_uge = re.search(r"\bUge[:\s]+(\d{1,2})\s*/\s*2026\b|\bUge\s+(\d{1,2})\b", linje, re.IGNORECASE)
        if not m_uge:
            continue

        uge_nr = int(m_uge.group(1) or m_uge.group(2))
        if not (1 <= uge_nr <= 53):
            continue

        # Kig på de næste og forrige linjer omkring ugenummeret for at finde tal 1-36 og eventuel dato
        vindue_foer = linjer[max(0, idx - 3):idx]
        vindue_efter = linjer[idx + 1:min(len(linjer), idx + 12)]

        dato_tekst = ""
        for k in (vindue_foer + vindue_efter):
            if re.search(r"\b(januar|februar|marts|april|maj|juni|juli|august|september|oktober|november|december)\b", k, re.IGNORECASE):
                dato_tekst = k
                break

        tal_kandidater = []
        for k in vindue_efter:
            # Stop hvis vi rammer næste uge
            if re.search(r"\bUge[:\s]+\d{1,2}\b", k, re.IGNORECASE):
                break
            for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", k):
                n = int(t)
                if n not in tal_kandidater:
                    tal_kandidater.append(n)

        # Forvent mindst 7 vindertal (+ evt. tillægstal)
        if len(tal_kandidater) >= 7:
            vindertal = sorted(tal_kandidater[:7])
            tillaegstal = tal_kandidater[7] if len(tal_kandidater) >= 8 else 0
            fundne.append({
                "uge": uge_nr,
                "aar": AAR,
                "dato": dato_tekst if dato_tekst else f"Uge {uge_nr}, {AAR}",
                "vindertal": vindertal,
                "tillaegstal": tillaegstal,
                "gevinster": { "7": 0, "6+1": 0, "6": 0, "5": 0, "4": 0 }
            })

    # Fjern eventuelle dubletter pr. uge (behold første forekomst)
    unikke_uger = {}
    for post in fundne:
        if post["uge"] not in unikke_uger:
            unikke_uger[post["uge"]] = post

    resultat = sorted(unikke_uger.values(), key=lambda x: (x["aar"], x["uge"]), reverse=True)
    print(f"Antal udtrukne trækninger for {AAR}: {len(resultat)}")
    for r in resultat[:10]:
        print("  EKSEMPEL:", r)
    return resultat


def opdater_json():
    nye = hent_arkiv_2026()
    if not nye:
        raise ValueError("Fandt ingen trækninger på arkivsiden – se linjerne i loggen ovenfor.")

    try:
        with open(JSON_FIL, "r", encoding="utf-8") as f:
            eksisterende = json.load(f)
    except FileNotFoundError:
        eksisterende = []

    # Flet nye trækninger ind uden at slette eksisterende
    samlet = {(p.get("aar"), p.get("uge")): p for p in eksisterende}
    for p in nye:
        samlet[(p["aar"], p["uge"])] = p

    sorteret = sorted(samlet.values(), key=lambda x: (x.get("aar", 0), x.get("uge", 0)), reverse=True)
    with open(JSON_FIL, "w", encoding="utf-8") as f:
        json.dump(sorteret, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    opdater_json()
