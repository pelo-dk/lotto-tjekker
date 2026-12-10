import json
import re
from playwright.sync_api import sync_playwright

JSON_FIL = "vindertal.json"
ARKIV_URL = "https://danskelotto.com/lotto/vindertal/arkiv-2026"
AAR = 2026


def parse_kr(tekst_beloeb):
    m = re.search(r"([\d\.]+)(?:,\d+)?\s*kr", tekst_beloeb)
    if not m:
        return 0
    hel_del = m.group(1).replace(".", "")
    return int(hel_del) if hel_del.isdigit() else 0


def udtraek_praemier_fra_side_tekst(body_text):
    gevinster = {"7": 0, "6+1": 0, "6": 0, "5": 0, "4": 0}
    linjer = [re.sub(r"\s+", " ", l).strip() for l in body_text.splitlines() if l.strip()]

    for i, l in enumerate(linjer):
        kontekst = " ".join(linjer[i:min(len(linjer), i + 5)])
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


def find_uge_og_dato(body_text, url):
    uge_m = re.search(r"Uge\s*:?\s*(\d{1,2})\s*/\s*2026", body_text, re.IGNORECASE)
    uge_nr = int(uge_m.group(1)) if uge_m else None

    dato_m = re.search(
        r"\b(mandag|tirsdag|onsdag|torsdag|fredag|lørdag|søndag),?\s+(\d{1,2}\.?\s+[a-zæøå]+\s+2026)",
        body_text,
        re.IGNORECASE
    )
    if dato_m:
        dato_str = f"{dato_m.group(1).lower()} {dato_m.group(2).lower()}"
    else:
        slug = url.rstrip("/").split("/")[-1].replace("-", " ")
        dato_str = slug

    return uge_nr, dato_str


def find_tal_fra_tekst(body_text):
    # Find tal 1-36 i linjer mellem dato/uge og Joker/Præmieprognose
    linjer = [re.sub(r"\s+", " ", l).strip() for l in body_text.splitlines() if l.strip()]
    tal_liste = []
    aktiv = False

    for l in linjer:
        if re.search(r"Uge\s*:?\s*\d{1,2}\s*/\s*2026", l, re.IGNORECASE) or re.search(
            r"\b(mandag|tirsdag|onsdag|torsdag|fredag|lørdag|søndag),?\s+\d{1,2}",
            l,
            re.IGNORECASE
        ):
            aktiv = True
        if not aktiv:
            continue
        if re.search(r"\b(Joker|Præmieprognose|1\.\s*Præmiepuljen)\b", l, re.IGNORECASE):
            break
        for t in re.findall(r"\b([1-9]|[12]\d|3[0-6])\b", l):
            n = int(t)
            if n not in tal_liste:
                tal_liste.append(n)
        if len(tal_liste) >= 8:
            break

    if len(tal_liste) < 8:
        return None, None
    return sorted(tal_liste[:7]), tal_liste[7]


def hent_2026_med_prognose():
    try:
        with open(JSON_FIL, "r", encoding="utf-8") as f:
            eksisterende = json.load(f)
    except FileNotFoundError:
        eksisterende = []

    samlet = {(p.get("aar"), p.get("uge")): p for p in eksisterende}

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

        links = page.evaluate("""() => {
            const anchors = Array.from(document.querySelectorAll('a[href]'));
            return anchors
                .map(a => a.href)
                .filter(href =>
                    href.includes('/lotto/vindertal/') &&
                    !href.includes('/arkiv') &&
                    href.includes('2026')
                );
        }""")

        unikke_urls = []
        set_urls = set()
        for u in links:
            clean = u.split("#")[0].rstrip("/")
            if clean not in set_urls:
                set_urls.add(clean)
                unikke_urls.append(clean)

        print(f"Fandt {len(unikke_urls)} træknings-URL'er for {AAR} på arkivsiden.")

        opdaterede_uger = 0
        for url in unikke_urls:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(1200)
                body_text = page.inner_text("body")

                uge_nr, dato_str = find_uge_og_dato(body_text, url)
                gevinster = udtraek_praemier_fra_side_tekst(body_text)
                vindertal, tillaegstal = find_tal_fra_tekst(body_text)

                if uge_nr is None:
                    print(f"Advarsel: kunne ikke finde ugenummer på {url}")
                    continue

                eksisterende_post = samlet.get((AAR, uge_nr))
                if vindertal is None and eksisterende_post:
                    vindertal = eksisterende_post.get("vindertal")
                    tillaegstal = eksisterende_post.get("tillaegstal")

                if vindertal is None:
                    print(f"Advarsel: kunne ikke finde 8 tal for uge {uge_nr} ({url})")
                    continue

                samlet[(AAR, uge_nr)] = {
                    "uge": uge_nr,
                    "aar": AAR,
                    "dato": dato_str,
                    "vindertal": vindertal,
                    "tillaegstal": tillaegstal,
                    "gevinster": gevinster
                }
                opdaterede_uger += 1
            except Exception as ex:
                print(f"Fejl på {url}: {ex}")

        browser.close()

    sorteret = sorted(samlet.values(), key=lambda x: (x.get("aar", 0), x.get("uge", 0)), reverse=True)
    print(f"Opdaterede {opdaterede_uger} uger; i alt {len(sorteret)} trækninger i {JSON_FIL}.")
    for t in sorteret[:5]:
        g = t.get("gevinster", {})
        print(f"  Uge {t.get('uge')}: 4 rigtige = {g.get('4', 0)} kr., 5 rigtige = {g.get('5', 0)} kr.")
    return sorteret


def opdater_json():
    sorteret = hent_2026_med_prognose()
    if not sorteret:
        raise ValueError("Ingen trækninger tilgængelige i vindertal.json.")

    with open(JSON_FIL, "w", encoding="utf-8") as f:
        json.dump(sorteret, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    opdater_json()
