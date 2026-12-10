import json
import re
from playwright.sync_api import sync_playwright

JSON_FIL = "vindertal.json"
ARKIV_URL = "https://danskelotto.com/lotto/vindertal/arkiv-2026"
AAR = 2026

MAANEDER_DA = {
    1: "januar", 2: "februar", 3: "marts", 4: "april",
    5: "maj", 6: "juni", 7: "juli", 8: "august",
    9: "september", 10: "oktober", 11: "november", 12: "december"
}


def parse_kr(tekst_beloeb):
    # F.eks. "162,00 kr." eller "70,00 kr." -> 162 eller 70
    m = re.search(r"([\d\.]+)(?:,\d+)?\s*kr", tekst_beloeb)
    if not m:
        return 0
    hel_del = m.group(1).replace(".", "")
    return int(hel_del) if hel_del.isdigit() else 0


def udtraek_praemier_fra_side_tekst(body_text):
    gevinster = {"7": 0, "6+1": 0, "6": 0, "5": 0, "4": 0}
    linjer = [re.sub(r"\s+", " ", l).strip() for l in body_text.splitlines() if l.strip()]

    for i, l in enumerate(linjer):
        kontekst = " ".join(linjer[i:min(len(linjer), i + 4)])
        if re.search(r"\b7 rigtige\b", l, re.IGNORECASE) and gevinster["7"] == 0:
            gevinster["7"] = parse_kr(kontekst)
        elif re.search(r"\b6 rigtige \+ 1 Tillægstal\b", l, re.IGNORECASE) and gevinster["6+1"] == 0:
            gevinster["6+1"] = parse_kr(kontekst)
        elif re.search(r"\b6 rigtige\b", l, re.IGNORECASE) and "+" not in l and gevinster["6"] == 0:
            gevinster["6"] = parse_kr(kontekst)
        elif re.search(r"\b5 rigtige\b", l, re.IGNORECASE) and gevinster["5"] == 0:
            gevinster["5"] = parse_kr(kontekst)
        elif re.search(r"\b4 rigtige\b", l, re.IGNORECASE) and gevinster["4"] == 0:
            gevinster["4"] = parse_kr(kontekst)

    return gevinster


def hent_2026_med_prognose():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="da-DK")
        page = context.new_page()

        page.goto(ARKIV_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        try:
            afvis = page.locator("button:has-text('Afvis'), button:has-text('Kun nødvendige'), button:has-text('Reject')").first
            if afvis.is_visible(timeout=2000):
                afvis.click()
                page.wait_for_timeout(800)
        except Exception:
            pass

        # Find alle links på arkivsiden, der peger på en specifik trækningsdato i 2026
        links = page.evaluate("""() => {
            const anchors = Array.from(document.querySelectorAll('a[href]'));
            return anchors
                .map(a => ({ href: a.href, text: (a.innerText || '').trim() }))
                .filter(item =>
                    item.href.includes('/lotto/vindertal/') &&
                    !item.href.includes('/arkiv') &&
                    item.href.includes('2026')
                );
        }""")

        # Fjern dubletter i URL'er og bevar rækkefølgen
        unikke_urls = []
        set_urls = set()
        for item in links:
            u = item["href"].split("#")[0].rstrip("/")
            if u not in set_urls:
                set_urls.add(u)
                unikke_urls.append(u)

        print(f"Fandt {len(unikke_urls)} træknings-URL'er for {AAR} på arkivsiden.")

        traekninger = []
        for url in unikke_urls:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(1200)
                body_text = page.inner_text("body")

                uge_m = re.search(r"\bUge[:\s]+(\d{1,2})\s*/\s*2026\b", body_text, re.IGNORECASE)
                if not uge_m:
                    continue
                uge_nr = int(uge_m.group(1))

                dato_m = re.search(
                    r"\b(mandag|tirsdag|onsdag|torsdag|fredag|lørdag|søndag)\s+(\d{1,2}\s+[a-zæøå]+\s+2026)",
                    body_text,
                    re.IGNORECASE
                )
                dato_str = f"{dato_m.group(1).lower()} {dato_m.group(2).lower()}" if dato_m else f"Uge {uge_nr}, {AAR}"

                # Find tal mellem 1 og 36 tæt på dato/uge-blokken
                linjer = [re.sub(r"\s+", " ", l).strip() for l in body_text.splitlines() if l.strip()]
                tal_liste = []
                for idx, l in enumerate(linjer):
                    if re.search(rf"\bUge[:\s]+0?{uge_nr}\s*/\s*2026\b", l, re.IGNORECASE):
                        for k in linjer[max(0, idx - 3):min(len(linjer), idx + 5)]:
                            for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", k):
                                n = int(t)
                                if n not in tal_liste:
                                    tal_liste.append(n)
                        break

                if len(tal_liste) < 8:
                    continue

                vindertal = sorted(tal_liste[:7])
                tillaegstal = tal_liste[7]
                gevinster = udtraek_praemier_fra_side_tekst(body_text)

                traekninger.append({
                    "uge": uge_nr,
                    "aar": AAR,
                    "dato": dato_str,
                    "vindertal": vindertal,
                    "tillaegstal": tillaegstal,
                    "gevinster": gevinster
                })
            except Exception as ex:
                print(f"Sprang {url} over pga. fejl: {ex}")

        browser.close()

    traekninger.sort(key=lambda x: (x["aar"], x["uge"]), reverse=True)
    print(f"Færdig: udtrak {len(traekninger)} trækninger med prognose for {AAR}.")
    for t in traekninger[:5]:
        print("  PRØVE:", t["uge"], t["dato"], "4 rigtige:", t["gevinster"]["4"], "5 rigtige:", t["gevinster"]["5"])
    return traekninger


def opdater_json():
    nye = hent_2026_med_prognose()
    if not nye:
        raise ValueError("Fandt ingen trækninger med prognose – tjek loggen for detaljer.")

    try:
        with open(JSON_FIL, "r", encoding="utf-8") as f:
            eksisterende = json.load(f)
    except FileNotFoundError:
        eksisterende = []

    samlet = {(p.get("aar"), p.get("uge")): p for p in eksisterende}
    for p in nye:
        samlet[(p["aar"], p["uge"])] = p

    sorteret = sorted(samlet.values(), key=lambda x: (x.get("aar", 0), x.get("uge", 0)), reverse=True)
    with open(JSON_FIL, "w", encoding="utf-8") as f:
        json.dump(sorteret, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    opdater_json()
