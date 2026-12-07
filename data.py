"""
data.py  Access to the database and fixed cost values (work package 1)

The data is stored in the SQLite database data/wohnort.db (built by scripts/build_db.py).
We read it as in exercise 7: connection with sqlite3, query with pd.read_sql and SELECT.
All tables are linked via the BFS number (bfs_nr) of the municipality.
"""

import sqlite3
from pathlib import Path

import pandas as pd

# Paths to the databases (Path as in exercise 7)
DB_PATH = Path(__file__).parent / "data" / "wohnort.db"
# Temporary storage (cache) for API answers. A separate file that doesn't go to GitHub
# (listed in .gitignore). This way wohnort.db doesn't change while the app is used.
CACHE_PATH = Path(__file__).parent / "data" / "cache.db"

# Household types for which we have tax data
HAUSHALTE = ["ledig", "verheiratet", "verheiratet_2_kinder"]

# Incomes for which we have tax data (CHF per year, gross)
EINKOMMENSSTUFEN = [50000, 75000, 100000, 150000, 200000, 300000]

# --- Fixed cost values for commuting (sources: data/raw/QUELLEN.md) ---

# Annual route pass 2nd class: (up to this many km, price per year in CHF).
# Read from tariff T650 of Alliance SwissPass (edition 01.06.2026).
OEV_PREISE = [
    (5, 684),
    (10, 999),
    (15, 1314),
    (20, 1602),
    (30, 1953),
    (40, 2295),
    (50, 2493),
    (60, 2682),
    (70, 2853),
    (80, 3024),
    (100, 3375),
    (120, 3717),
]
# Anyone travelling further buys a GA (2nd class, from December 2026)
GA_PREIS = 4095
# An annual pass costs as much as 9 monthly passes (tariff T650). Monthly pass = annual price / 9.
MONATE_PRO_JAHRESABO = 9

# Pass selection in the app: key -> text for the user
OEV_ABOS = {
    "guenstigstes": "Cheapest automatically (route pass or GA)",
    "jahr": "Route pass, annual",
    "monat": "Route pass, monthly (cancellable monthly)",
    "ga": "Buy a new GA",
    "ga_vorhanden": "I already have a GA (costs nothing extra)",
}

# Car, TCS cost per kilometre 2026: with purchase and insurance 74 Rp. per km,
# only fuel, maintenance and tyres 28 Rp. per km (if you already have a car)
AUTO_CHF_PRO_KM = 0.74
AUTO_CHF_PRO_KM_VORHANDEN = 0.28

# Working weeks per year (52 weeks minus holidays and public holidays)
ARBEITSWOCHEN = 46


def get_municipalities():
    """All municipalities with bfs_nr, name, kanton, lat, lon."""
    con = sqlite3.connect(DB_PATH)
    gemeinden = pd.read_sql("SELECT bfs_nr, name, kanton, lat, lon FROM gemeinden ORDER BY name", con)
    con.close()
    return gemeinden


def get_tax(einkommen, haushalt):
    """
    Returns the income tax per municipality (CHF per year).

    The database only contains the incomes from EINKOMMENSSTUFEN. For an income
    in between we use the rule of three between the level below and the level above.
    Example: 125,000 CHF lies exactly halfway between 100,000 and 150,000,
    so we take the tax halfway between these two levels.

    Parameters:
        einkommen: gross income in CHF per year
        haushalt:  "ledig", "verheiratet" or "verheiratet_2_kinder"

    Returns: DataFrame with bfs_nr, steuer_chf
    """
    # Limit the income to the range for which we have data
    if einkommen < EINKOMMENSSTUFEN[0]:
        einkommen = EINKOMMENSSTUFEN[0]
    if einkommen > EINKOMMENSSTUFEN[-1]:
        einkommen = EINKOMMENSSTUFEN[-1]

    unten = EINKOMMENSSTUFEN[0]
    oben = EINKOMMENSSTUFEN[1]
    for i in range(len(EINKOMMENSSTUFEN) - 1):
        if EINKOMMENSSTUFEN[i] <= einkommen <= EINKOMMENSSTUFEN[i + 1]:
            unten = EINKOMMENSSTUFEN[i]
            oben = EINKOMMENSSTUFEN[i + 1]
            break

    abfrage = "SELECT bfs_nr, steuer_chf FROM steuern WHERE haushalt = ? AND einkommen = ?"
    con = sqlite3.connect(DB_PATH)
    steuer_unten = pd.read_sql(abfrage, con, params=(haushalt, unten))
    steuer_oben = pd.read_sql(abfrage, con, params=(haushalt, oben))
    con.close()

    steuer_unten = steuer_unten.rename(columns={"steuer_chf": "steuer_unten"})
    steuer_oben = steuer_oben.rename(columns={"steuer_chf": "steuer_oben"})
    steuern = steuer_unten.merge(steuer_oben, on="bfs_nr")

    # Rule of three: how far does the income lie between the two levels? (0 = below, 1 = above)
    anteil = (einkommen - unten) / (oben - unten)
    steuern["steuer_chf"] = steuern["steuer_unten"] + anteil * (steuern["steuer_oben"] - steuern["steuer_unten"])
    steuern["steuer_chf"] = steuern["steuer_chf"].round()
    return steuern[["bfs_nr", "steuer_chf"]]


def get_rent(zimmer):
    """
    Estimated monthly rent per municipality (bfs_nr, miete_chf) for 1 to 6 rooms.

    The estimate itself is in scripts/build_db.py, because the BFS only publishes rents per
    canton and per municipality type.
    """
    con = sqlite3.connect(DB_PATH)
    mieten = pd.read_sql("SELECT bfs_nr, miete_chf FROM mieten WHERE zimmer = ?", con, params=(zimmer,))
    con.close()
    return mieten


def get_cache_connection():
    """Opens the cache for API answers and creates the tables if they are missing."""
    con = sqlite3.connect(CACHE_PATH)
    with con:
        # Public transport travel time per municipality and workplace (transport.opendata.ch)
        con.execute("""
            CREATE TABLE IF NOT EXISTS oev_zeiten (
                bfs_nr INTEGER,
                ziel TEXT,
                minuten REAL
            )""")
        # Car and bike time per municipality and workplace (openrouteservice)
        con.execute("""
            CREATE TABLE IF NOT EXISTS route_cache (
                bfs_nr INTEGER,
                ziel TEXT,
                profil TEXT,
                minuten REAL,
                km REAL
            )""")
    return con


def jahresabo_preis(km):
    """Price of an annual route pass in CHF from the table OEV_PREISE (too far: GA price)."""
    for bis_km, preis in OEV_PREISE:
        if km <= bis_km:
            return preis
    return GA_PREIS


def oev_kosten(km, abo="guenstigstes"):
    """
    Public transport costs per year in CHF.

    Parameters:
        km:  route km (one trip)
        abo: a key from OEV_ABOS
    """
    jahresabo = jahresabo_preis(km)
    if abo == "ga_vorhanden":
        return 0
    if abo == "ga":
        return GA_PREIS
    if abo == "monat":
        # 12 monthly passes; a monthly pass costs one ninth of the annual pass
        return round(12 * jahresabo / MONATE_PRO_JAHRESABO)
    if abo == "jahr":
        return jahresabo
    # "guenstigstes": the annual pass or the GA, whichever is cheaper
    return min(jahresabo, GA_PREIS)


def auto_kosten(km, buerotage, hat_auto):
    """
    Car costs per year in CHF.

    Parameters:
        km:        road distance for one trip
        buerotage: days per week on which you drive to the office
        hat_auto:  True = the car already exists, only the driving costs count
    """
    if hat_auto:
        preis_pro_km = AUTO_CHF_PRO_KM_VORHANDEN
    else:
        preis_pro_km = AUTO_CHF_PRO_KM
    # there and back = 2 trips per office day
    km_pro_jahr = km * 2 * buerotage * ARBEITSWOCHEN
    return round(km_pro_jahr * preis_pro_km)


# --- Quick test: only runs with "python data.py", not when app.py imports the file ---
if __name__ == "__main__":
    print(get_municipalities().head())
    print(get_tax(125000, "ledig").head())
    print(get_rent(3).head())
    for abo in OEV_ABOS:
        print("Public transport 12 km,", abo, ":", oev_kosten(12, abo), "CHF")
    print("Car 20 km, 5 days:", auto_kosten(20, 5, False), "CHF")
