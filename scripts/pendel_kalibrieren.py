"""
pendel_kalibrieren.py determines the estimation formula for the commute time (task 2.3)
"""

import sys
import time
from pathlib import Path

import pandas as pd
import requests
from sklearn.linear_model import LinearRegression

# So that we can import api.py from within the folder scripts/
sys.path.append(str(Path(__file__).resolve().parent.parent))
from api import TRANSPORT_URL, dauer_in_minuten, geocode, haversine_km

# Deliberately mixed: near and far, town and country, different workplaces
VERBINDUNGEN = [
    ("Wetzikon", "Zürich HB"),
    ("Uster", "Zürich HB"),
    ("Bülach", "Zürich HB"),
    ("Winterthur", "Zürich HB"),
    ("Baden", "Zürich HB"),
    ("Zug", "Zürich HB"),
    ("Rapperswil SG", "Zürich HB"),   # only "Rapperswil" finds Rapperswil BE!
    ("Einsiedeln", "Zürich HB"),
    ("Frauenfeld", "Zürich HB"),
    ("Aarau", "Zürich HB"),
    ("Luzern", "Zürich HB"),
    ("Chur", "Zürich HB"),
    ("Basel", "Zürich HB"),         # more long routes, so that not Chur
    ("Schaffhausen", "Zürich HB"),  # alone determines the slope
    ("Glarus", "Zürich HB"),
    ("Wil SG", "St. Gallen"),
    ("Herisau", "St. Gallen"),
    ("Thun", "Bern"),
    ("Fribourg", "Bern"),
]

zeilen = []
for start, ziel in VERBINDUNGEN:
    ort_start = geocode(start)
    ort_ziel = geocode(ziel)
    if ort_start is None or ort_ziel is None:
        print("Place not found, skipped:", start, ziel)
        continue
    km = haversine_km(ort_start[0], ort_start[1], ort_ziel[0], ort_ziel[1])

    # Always the same departure time as in the app: Monday 07:30
    params = {}
    params["from"] = start
    params["to"] = ziel
    params["date"] = "2026-11-23"   # a Monday
    params["time"] = "07:30"
    params["limit"] = 1
    r = requests.get(TRANSPORT_URL, params=params, timeout=15)
    if r.status_code != 200 or len(r.json()["connections"]) == 0:
        print("No connection, skipped:", start, ziel)
        continue
    minuten = dauer_in_minuten(r.json()["connections"][0]["duration"])

    # Also print the name found, so that wrong hits are seen immediately
    print(f"{start:>13} -> {ziel:<11} {km:6.1f} km  {minuten:4d} min  ({ort_start[2]})")
    zeilen.append({"km": km, "minuten": minuten})
    time.sleep(1)   # short pause so we don't overload the API (fair use)

df = pd.DataFrame(zeilen)

# Linear regression as in exercise 05: Y = b0 + b1 * X
modell = LinearRegression()
modell.fit(df[["km"]], df["minuten"])
a = modell.intercept_
b = modell.coef_[0]

print()
print(f"Result: minutes = {a:.1f} + {b:.2f} * km")
print(f"Enter in api.py: PENDEL_A = {a:.1f} and PENDEL_B = {b:.2f}")

# How well does the line fit? Mean deviation in minutes
df["geschaetzt"] = modell.predict(df[["km"]])
abweichung = (df["minuten"] - df["geschaetzt"]).abs().mean()
print(f"Mean deviation of the estimate: {abweichung:.0f} minutes")
