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

        data = page.evaluate("""() => {
            const isVisible = (el) => {
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
                    return false;
                }
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            };

            // Find positionen for ordene 'Vindertal' og 'Tillægstal'
            let vindertalY = null;
            let tillaegY = null;

            const allEls = Array.from(document.querySelectorAll('*'));
            for (const el of allEls) {
                if (!isVisible(el) || el.children.length > 2) continue;
                const txt = (el.innerText || '').trim();
                const rect = el.getBoundingClientRect();
                if (/^vindertal$/i.test(txt) && vindertalY === null && rect.top > 100) {
                    vindertalY = rect.top + rect.height / 2;
                }
                if (/^tillægstal$/i.test(txt) && tillaegY === null && rect.top > 100) {
                    tillaegY = rect.top + rect.height / 2;
                }
            }

            // Saml alle synlige tal mellem 1 og 36 med deres koordinater
            const numNodes = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const txt = node.textContent.trim();
                if (/^([1-9]|[12]\\d|3[0-6])$/.test(txt)) {
                    const el = node.parentElement;
                    if (el && isVisible(el)) {
                        const rect = el.getBoundingClientRect();
                        if (rect.top > 100) {
                            numNodes.push({
                                val: parseInt(txt, 10),
                                cx: rect.left + rect.width / 2,
                                cy: rect.top + rect.height / 2,
                                w: rect.width,
                                h: rect.height
                            });
                        }
                    }
                }
            }

            return { vindertalY, tillaegY, numNodes };
        }""")

        browser.close()

    uge_match = re.search(r"\bUGE\s*(\d{1,2})\b", tekst, re.IGNORECASE)
    uge = int(uge_match.group(1)) if uge_match else datetime.now().isocalendar()[1]

    dato_match = re.search(r"\bLØRDAG\s*(\d{1,2}\.\s*[A-ZÆØÅa-zæøå]+)", tekst, re.IGNORECASE)
    dato = dato_match.group(1).lower() if dato_match else datetime.now().strftime("%d. %B")
    aar = datetime.now().year

    vindertalY = data.get("vindertalY")
    tillaegY = data.get("tillaegY")
    num_nodes = data.get("numNodes", [])

    vindertal = None
    tillaegstal = None

    # Find 7 unikke tal tæt på 'Vindertal' (inden for 140 px lodret), sorteret fra venstre mod højre
    if vindertalY is not None:
        naer_vindertal = [
            n for n in num_nodes
            if abs(n["cy"] - vindertalY) <= 140 and n["cy"] >= vindertalY - 30
        ]
        naer_vindertal.sort(key=lambda n: (round(n["cy"] / 20), n["cx"]))

        unikke_v = []
        for n in naer_vindertal:
            if n["val"] not in unikke_v:
                unikke_v.append(n["val"])
            if len(unikke_v) == 7:
                break

        if len(unikke_v) == 7 and unikke_v != [1, 2, 3, 4, 5, 6, 7]:
            vindertal = sorted(unikke_v)

    # Find tillægstal tæt på 'Tillægstal' (inden for 140 px lodret), som ikke er blandt vindertallene
    if vindertal is not None:
        tillaeg_kandidater = []
        if tillaegY is not None:
            tillaeg_kandidater = [
                n for n in num_nodes
                if abs(n["cy"] - tillaegY) <= 140 and n["val"] not in vindertal
            ]
            tillaeg_kandidater.sort(key=lambda n: abs(n["cy"] - tillaegY))

        if not tillaeg_kandidater:
            # Ellers kig lige efter vindertal-gruppen
            tillaeg_kandidater = [
                n for n in num_nodes
                if abs(n["cy"] - vindertalY) <= 140 and n["val"] not in vindertal
            ]

        if tillaeg_kandidater:
            tillaegstal = tillaeg_kandidater[0]["val"]

    if not vindertal or tillaegstal is None:
        raise ValueError(
            f"Kunne ikke finde pålidelige vindertal/tillægstal. vindertalY={vindertalY}, "
            f"tillaegY={tillaegY}, fundet_vindertal={vindertal}, tillaeg={tillaegstal}"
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
