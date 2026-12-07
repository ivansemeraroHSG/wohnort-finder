"""
grenzen_aufbereiten.py adapts the BFS municipal boundaries (as of 1.1.2025) to the municipalities 2026
"""

import json
from pathlib import Path

import pandas as pd

ORDNER = Path(__file__).parent.parent
QUELLE = ORDNER / "data" / "raw" / "gemeindegrenzen" / "Communes_K4_20250101_4326.geojson"
GEMEINDEN = ORDNER / "data" / "raw" / "gemeinden_2026.csv"
ZIEL = ORDNER / "data" / "gemeindegrenzen_2026.geojson"

# Municipalities that merged between 1.1.2025 and 1.1.2026 or
# received a new BFS number: old number -> new number
# Source: official BFS register of municipalities, mutations 2025
FUSIONEN = {
    700: 6831,    # Moutier moves from BE to JU
    2016: 2056,   # Fétigny -> Fétigny-Ménières
    2027: 2056,   # Ménières -> Fétigny-Ménières
    2278: 2262,   # Ulmiz -> Gurmels
    2520: 2525,   # Halten -> Kriegstetten
    2529: 2525,   # Oekingen -> Kriegstetten
    4122: 4095,   # Villnachern -> Brugg
    5064: 5073,   # Bodio -> Giornico
    5078: 5079,   # Prato (Leventina) -> Quinto
    5146: 5395,   # Astano -> Lema
    5149: 5395,   # Bedigliora -> Lema
    5181: 5395,   # Curio -> Lema
    5200: 5395,   # Miglieglia -> Lema
    5207: 5395,   # Novaggio -> Lema
}

# Read boundaries 2025
with open(QUELLE, encoding="utf-8") as datei:
    grenzen_2025 = json.load(datei)

# Collect all areas per municipality 2026 (dictionary: new BFS number -> list of areas)
# In a merger the areas of several old municipalities end up under the same new number
flaechen = {}
for gemeinde in grenzen_2025["features"]:
    alte_nr = gemeinde["properties"]["GDENR"]
    if alte_nr in FUSIONEN:
        neue_nr = FUSIONEN[alte_nr]
    else:
        neue_nr = alte_nr
    if neue_nr not in flaechen:
        flaechen[neue_nr] = []

    # A municipality is a «Polygon» (one area) or a «MultiPolygon» (several areas)
    # We always store a list of areas
    geometrie = gemeinde["geometry"]
    if geometrie["type"] == "Polygon":
        flaechen[neue_nr].append(geometrie["coordinates"])
    else:
        for polygon in geometrie["coordinates"]:
            flaechen[neue_nr].append(polygon)

# Names of the municipalities 2026 (dictionary: BFS number -> name)
gemeinden = pd.read_csv(GEMEINDEN)
namen = {}
for nr, name in zip(gemeinden["BfsCode"], gemeinden["Name"]):
    namen[nr] = name

# Assemble the new GeoJSON file: one area per municipality 2026
features = []
for bfs_nr in flaechen:
    features.append({
        "type": "Feature",
        "properties": {"bfs_nr": bfs_nr, "name": namen.get(bfs_nr)},
        "geometry": {"type": "MultiPolygon", "coordinates": flaechen[bfs_nr]},
    })
with open(ZIEL, "w", encoding="utf-8") as datei:
    json.dump({"type": "FeatureCollection", "features": features}, datei)

# Check: every municipality of the 2026 list needs exactly one area
ohne_flaeche = []
for nr in namen:
    if nr not in flaechen:
        ohne_flaeche.append(nr)
print("Areas 2025:", len(grenzen_2025["features"]), "| municipalities 2026:", len(features))
print("Municipalities without area:", ohne_flaeche)
print("Done:", ZIEL)
