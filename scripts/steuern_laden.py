"""
steuern_laden.py loads the tax burden of all municipalities from the ESTV tax calculator (once)
AI note: The ESTV offers no official API. Claude (Anthropic) found the unofficial interface
behind the ESTV tax calculator website and helped set up the request fields -> reviewed and run by the team
"""

import time
from pathlib import Path

import pandas as pd
import requests

URL = "https://swisstaxcalculator.estv.admin.ch/delegate/ost-integration/v1/maps/income-tax-values/DE"
STEUERJAHR = 2026
ZIEL = Path(__file__).resolve().parent.parent / "data" / "raw" / "steuern_2026.csv"

# Number of the household type in the ESTV form -> our name
HAUSHALTE = {1: "ledig", 5: "verheiratet", 7: "verheiratet_2_kinder"}

# Gross employment income in CHF; for values in between the app uses the rule of three
EINKOMMEN = [50_000, 75_000, 100_000, 150_000, 200_000, 300_000]

PAUSE_SEK = 2  # unofficial interface, so we deliberately query slowly


def abfragen(haushalt_nr, einkommen):
    """Tax burden of all municipalities for one household type and one income."""
    # Fields as the website sends them for the geographical comparison
    # confession 5 = no denomination, i.e. without church tax
    # Only one income is possible per query, several lead to a server error
    anfrage = {
        "massExportModelId": haushalt_nr,
        "belastungsVergleich": 2,
        "taxGroup": 99,
        "confession": 5,
        "incomes": [einkommen],
        "fortunes": [],
        "klasse": 1,
        "simKey": None,
        "simName": None,
        "years": [STEUERJAHR],
        "output": 1,
        "considerMaximumExposureLimit": False,
        "investmentIncome": None,
    }
    # POST instead of GET because the website sends the request as JSON (as with openrouteservice)
    antwort = requests.post(URL, json=anfrage, timeout=60)
    antwort.raise_for_status()
    return antwort.json()["data"]


zeilen = []
for haushalt_nr, haushalt in HAUSHALTE.items():
    for einkommen in EINKOMMEN:
        print(f"{haushalt}, {einkommen} CHF ...")
        for g in abfragen(haushalt_nr, einkommen):
            zeilen.append({
                "bfs_nr": g["bfsId"],
                "gemeinde": g["municipality"],
                "kanton": g["canton"],
                "haushalt": haushalt,
                "einkommen": einkommen,
                "steuer_chf": g["totalAbsoluteTax"][0],
            })
        time.sleep(PAUSE_SEK)

steuern = pd.DataFrame(zeilen)
steuern.to_csv(ZIEL, index=False)
print(f"Done: {len(steuern)} rows saved in {ZIEL}")
