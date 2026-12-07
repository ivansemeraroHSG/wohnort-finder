"""
build_db.py builds the SQLite database data/wohnort.db from the raw data in data/raw/
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd

# Project folder (one level above scripts/)
ORDNER = Path(__file__).parent.parent
RAW = ORDNER / "data" / "raw"
DB = ORDNER / "data" / "wohnort.db"
GRENZEN = ORDNER / "data" / "gemeindegrenzen_2026.geojson"

# Canton abbreviations in the order of the BFS (CantonId 1 = ZH, 2 = BE, ...)
KANTON_KUERZEL = [
    "ZH", "BE", "LU", "UR", "SZ", "OW", "NW", "GL", "ZG", "FR", "SO", "BS", "BL",
    "SH", "AR", "AI", "SG", "GR", "AG", "TG", "TI", "VD", "VS", "NE", "GE", "JU",
]

# In the BFS rent tables: number of rooms -> column with the rent (6 = "6 and more")
MIET_SPALTEN = {1: 3, 2: 5, 3: 7, 4: 9, 5: 11, 6: 13}

# Number of rows below «Schweiz» in the rent tables
ANZAHL_KANTONE = 26
ANZAHL_TYPGRUPPEN = 5


def typ_gruppe(typ):
    """
    Assigns the municipality type (11 to 33) to one of the 5 groups of the BFS rent table.

    First digit: 1 = urban, 2 = periurban, 3 = rural.
    The three urban types (11, 12, 13) stay separate (group 1, 2, 3),
    periurban becomes group 4, rural group 5.
    """
    erste_ziffer = typ // 10
    zweite_ziffer = typ % 10
    if erste_ziffer == 1:
        return zweite_ziffer
    elif erste_ziffer == 2:
        return 4
    else:
        return 5


def mittelpunkte_laden():
    """
    Coordinates of each municipality from the file with the municipal boundaries.

    A municipality can consist of several partial areas (e.g. an exclave). We take
    the largest partial area and from it the mean of all corner points. As a measure of size
    we use the rectangle around the area (width × height), which is simpler than the real area.
    """
    with open(GRENZEN, encoding="utf-8") as datei:
        grenzen = json.load(datei)

    zeilen = []
    for gemeinde in grenzen["features"]:
        # Find the largest partial area. polygon[0] is the outer edge, as a list of [lon, lat].
        rand = []
        groesste = 0
        for polygon in gemeinde["geometry"]["coordinates"]:
            lons = []
            lats = []
            for lon, lat in polygon[0]:
                lons.append(lon)
                lats.append(lat)
            groesse = (max(lons) - min(lons)) * (max(lats) - min(lats))
            if groesse > groesste:
                groesste = groesse
                rand = polygon[0]
        # Mean of the corner points. Note: GeoJSON stores [lon, lat].
        summe_lon = 0
        summe_lat = 0
        for lon, lat in rand:
            summe_lon = summe_lon + lon
            summe_lat = summe_lat + lat
        zeilen.append({
            "bfs_nr": gemeinde["properties"]["bfs_nr"],
            "lat": round(summe_lat / len(rand), 4),
            "lon": round(summe_lon / len(rand), 4),
        })
    return pd.DataFrame(zeilen)


def gemeinden_laden():
    """List of municipalities 2026 with canton, municipality type group and coordinates."""
    roh = pd.read_csv(RAW / "gemeinden_2026.csv")
    gemeinden = pd.DataFrame()
    gemeinden["bfs_nr"] = roh["BfsCode"]
    gemeinden["name"] = roh["Name"]
    gemeinden["kanton_id"] = roh["CantonId"]
    kantone = []
    for kanton_id in roh["CantonId"]:
        kantone.append(KANTON_KUERZEL[kanton_id - 1])   # lists start at 0
    gemeinden["kanton"] = kantone
    gruppen = []
    for typ in roh["GDETYP2020_9"]:
        gruppen.append(typ_gruppe(typ))
    gemeinden["typ_gruppe"] = gruppen
    return gemeinden.merge(mittelpunkte_laden(), on="bfs_nr")


def miettabelle_laden(dateiname, anzahl_regionen):
    """
    Rents 2024 from a BFS Excel table: one row per region and number of rooms.

    The row «Schweiz» gets the number 0, the regions below it 1, 2, 3 ...
    """
    roh = pd.read_excel(RAW / dateiname, sheet_name="2024", header=None)

    # Find the row in which «Schweiz» is in the first column
    start = 0
    for i in range(len(roh)):
        if str(roh.iloc[i, 0]).strip() == "Schweiz":
            start = i
            break

    zeilen = []
    for nr in range(anzahl_regionen + 1):   # Switzerland + all regions
        region = roh.iloc[start + nr]
        for zimmer, spalte in MIET_SPALTEN.items():
            # The BFS writes uncertain values in brackets "(1234)" and suppressed ones as "X"
            text = str(region[spalte]).replace("(", "").replace(")", "").strip()
            if text == "X":
                miete = None
            else:
                miete = float(text)
            zeilen.append({"nr": nr, "zimmer": zimmer, "miete_chf": miete})
    return pd.DataFrame(zeilen)


def mieten_schaetzen(gemeinden, mieten_kanton, mieten_typ):
    """
    Estimated monthly rent per municipality and number of rooms.

    The BFS has no rents per municipality. We estimate:
        rent = cantonal rent × (rent of the municipality type / rent Switzerland)
    Example: rural municipalities are approx. 14 % cheaper than the average across Switzerland,
    so for a rural municipality we take the cantonal rent minus 14 %.
    """
    # Lookup tables as dictionaries: (nr, zimmer) -> rent
    kanton = {}
    for nr, zimmer, miete in zip(mieten_kanton["nr"], mieten_kanton["zimmer"], mieten_kanton["miete_chf"]):
        kanton[(nr, zimmer)] = miete
    typ = {}
    for nr, zimmer, miete in zip(mieten_typ["nr"], mieten_typ["zimmer"], mieten_typ["miete_chf"]):
        typ[(nr, zimmer)] = miete

    zeilen = []
    for bfs_nr, kanton_id, gruppe in zip(gemeinden["bfs_nr"], gemeinden["kanton_id"], gemeinden["typ_gruppe"]):
        for zimmer in MIET_SPALTEN:
            miete_kanton = kanton[(kanton_id, zimmer)]
            miete_typ = typ[(gruppe, zimmer)]
            miete_schweiz = kanton[(0, zimmer)]   # number 0 = Switzerland
            if pd.isna(miete_kanton):
                # cantonal value suppressed by the BFS: then the value of the municipality type applies
                miete = miete_typ
            else:
                miete = miete_kanton * miete_typ / miete_schweiz
            zeilen.append({"bfs_nr": bfs_nr, "zimmer": zimmer, "miete_chf": round(miete)})
    return pd.DataFrame(zeilen)


# --- Main program ---
gemeinden = gemeinden_laden()
steuern = pd.read_csv(RAW / "steuern_2026.csv")[["bfs_nr", "haushalt", "einkommen", "steuer_chf"]]
mieten_kanton = miettabelle_laden("mieten_pro_kanton.xlsx", ANZAHL_KANTONE)
mieten_typ = miettabelle_laden("mieten_pro_gemeindetyp.xlsx", ANZAHL_TYPGRUPPEN)
mieten = mieten_schaetzen(gemeinden, mieten_kanton, mieten_typ)

# Delete the old database and write it again (df.to_sql writes a table into the database)
if DB.exists():
    DB.unlink()
con = sqlite3.connect(DB)
gemeinden[["bfs_nr", "name", "kanton", "lat", "lon"]].to_sql("gemeinden", con, index=False)
steuern.to_sql("steuern", con, index=False)
mieten.to_sql("mieten", con, index=False)
con.close()

# Quick check
print("Municipalities:", len(gemeinden), "| without coordinates:", gemeinden["lat"].isna().sum())
print("Tax rows:", len(steuern))
print("Rent rows:", len(mieten), "| empty:", mieten["miete_chf"].isna().sum())
print("Done:", DB)
