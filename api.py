"""
api.py Workplace and commuting: coordinates, commute times and commute costs (work package 2)
We implemented the openrouteservice query ourselves.

APIs used (all free):
- swisstopo SearchServer:  address -> coordinates (GET, as in exercise 6/7)
- transport.opendata.ch:   public transport connections (GET, as in exercise 7)
- openrouteservice:        travel time by car and bike (POST, needs a key).
  The key is stored locally in .streamlit/secrets.toml, online in the settings
  of Streamlit Cloud (st.secrets, as in the Streamlit demo of exercise 7
"""

import math
import time
from datetime import date, timedelta

import pandas as pd
import requests
import streamlit as st

from data import auto_kosten, get_cache_connection, oev_kosten

SWISSTOPO_URL = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
TRANSPORT_URL = "https://transport.opendata.ch/v1/connections"
ORS_URL = "https://api.openrouteservice.org/v2/matrix/"

# --- Settings for the queries ---
TIMEOUT_SEK = 10        # wait this long for an answer, then give up
ORS_TIMEOUT_SEK = 30    # openrouteservice calculates all municipalities at once, which takes longer
ABFAHRT = "07:30"       # same departure time for all municipalities so they can be compared
ANZAHL_LIVE = 50        # this many nearby municipalities are queried live (fair use of the API)
PAUSE_SEK = 0.2         # short pause between two queries (fair use)
MAX_FEHLER = 3          # this many errors in a row: API disrupted, we stop
KEINE_VERBINDUNG = -1   # API answered, but found no suitable connection
ZUGANG_MIN = 5          # walk from home to the stop; the timetable counts from the stop

# Railway operating points (e.g. switches) are not stops. swisstopo writes
# this into the field «detail»; we skip such hits.
KEINE_HALTESTELLE = ["spurwechsel", "betriebspunkt", "anschlusspunkt", "abzweigung", "dienststation"]

# If the timetable finds a place for the municipality name that is more than 15 km from the
# municipality's centre, it was the wrong place (e.g. a street with the same name).
MAX_ABSTAND_KM = 15

# --- Estimate when we have no real time ---
# Public transport minutes = PENDEL_A + PENDEL_B × km straight-line distance.
# The values come from scripts/pendel_kalibrieren.py (linear regression over real
# public transport connections, 20.11.2026). The formula tends to give times that are too short; that is why
# we query the municipalities shown in the app live.
PENDEL_A = 7.5     # fixed minutes: walking to the stop, waiting
PENDEL_B = 0.76    # minutes per km straight-line distance
# Roads are longer than the straight line: road km = straight line × 1.35
UMWEG = 1.35
# Average speed for the estimate (km/h)
TEMPO_KMH = {"auto": 76, "velo": 18}

# --- openrouteservice ---
ORS_PROFIL = {"auto": "driving-car", "velo": "cycling-regular"}
VELO_MAX_KM = 25   # only query bike for municipalities up to 25 km straight-line distance (hardly anyone cycles further)

ERDRADIUS_KM = 6371


def geocode(adresse):
    """
    Looks up an address at swisstopo.

    Returns: (lat, lon, name found) or None if nothing was found.
    """
    params = {}
    params["searchText"] = adresse
    params["type"] = "locations"
    try:
        r = requests.get(SWISSTOPO_URL, params=params, timeout=TIMEOUT_SEK)
    except requests.exceptions.RequestException:   # e.g. no internet
        return None
    if r.status_code != 200:
        return None
    treffer = r.json()["results"]
    if len(treffer) == 0:
        return None

    # swisstopo returns the best hit first. We skip operating points.
    attrs = treffer[0]["attrs"]
    for eintrag in treffer:
        detail = eintrag["attrs"].get("detail", "")
        ist_haltestelle = True
        for wort in KEINE_HALTESTELLE:
            if wort in detail:
                ist_haltestelle = False
        if ist_haltestelle:
            attrs = eintrag["attrs"]
            break

    # The name contains HTML like <b>Zürich</b> <i>train</i>: <i>…</i> removed entirely, <b> and </b> removed
    name = attrs["label"]
    while "<i>" in name and "</i>" in name:
        start = name.index("<i>")
        ende = name.index("</i>") + len("</i>")
        name = name[:start] + name[ende:]
    name = name.replace("<b>", "").replace("</b>", "")
    return (attrs["lat"], attrs["lon"], name.strip())


def haversine_km(lat1, lon1, lat2, lon2):
    """Straight-line distance in km between two points (haversine formula, en.wikipedia.org/wiki/Haversine_formula)."""
    # The earth is a sphere, so Pythagoras is not enough.
    # math.sin and math.cos work in radians, not in degrees.
    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)
    d_lat = lat2 - lat1
    d_lon = lon2 - lon1
    a = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    return 2 * ERDRADIUS_KM * math.asin(math.sqrt(a))


def dauer_in_minuten(dauer):
    """Travel time from transport.opendata.ch in minutes, e.g. "00d01:12:00" -> 72."""
    tage = int(dauer[0:2])
    stunden = int(dauer[3:5])
    minuten = int(dauer[6:8])
    return tage * 24 * 60 + stunden * 60 + minuten


def naechster_montag():
    """Date of next Monday as text, e.g. "2026-11-30"."""
    heute = date.today()
    tage_bis_montag = 7 - heute.weekday()   # weekday(): Monday = 0, Sunday = 6
    return (heute + timedelta(days=tage_bis_montag)).isoformat()


def oev_ortsname(name):
    """Municipality name in timetable spelling, e.g. "Kilchberg (ZH)" -> "Kilchberg ZH"."""
    return name.replace(" (", " ").replace(")", "")


def live_oev_minuten(gemeinde_name, gemeinde_lat, gemeinde_lon, ziel):
    """
    Real public transport travel time from a municipality to the workplace (next Monday, 07:30).

    Parameters:
        gemeinde_name: name of the municipality, e.g. "Uster"
        gemeinde_lat, gemeinde_lon: centre of the municipality (for checking)
        ziel: workplace as text "lat,lon"

    Returns: minutes of the fastest connection, KEINE_VERBINDUNG or None (API not reachable)
    """
    params = {}
    params["from"] = oev_ortsname(gemeinde_name)
    params["to"] = ziel
    params["date"] = naechster_montag()
    params["time"] = ABFAHRT
    params["limit"] = 4   # four connections, of which we take the fastest
    try:
        r = requests.get(TRANSPORT_URL, params=params, timeout=TIMEOUT_SEK)
    except requests.exceptions.RequestException:
        return None
    # 429 = too many requests, 500 and above = server problem
    if r.status_code == 429 or r.status_code >= 500:
        return None
    if r.status_code != 200:
        return KEINE_VERBINDUNG
    verbindungen = r.json()["connections"]
    if len(verbindungen) == 0:
        return KEINE_VERBINDUNG

    # Check: is the departure stop really close to the municipality?
    haltestelle = verbindungen[0]["from"]["station"]["coordinate"]   # x = lat, y = lon
    if haltestelle["x"] is not None:
        abstand = haversine_km(gemeinde_lat, gemeinde_lon, haltestelle["x"], haltestelle["y"])
        if abstand > MAX_ABSTAND_KM:
            return KEINE_VERBINDUNG

    schnellste = None
    for verbindung in verbindungen:
        minuten = dauer_in_minuten(verbindung["duration"])
        if schnellste is None or minuten < schnellste:
            schnellste = minuten
    return schnellste


def oev_zeiten(ziel_lat, ziel_lon, gemeinden, extra_nrs=None, fortschritt=None):
    """
    Public transport commute time from each municipality to the workplace.

    Queried live are the ANZAHL_LIVE nearest municipalities and all municipalities in
    extra_nrs (the ones shown in the app). All others we estimate from the straight-line distance.
    Real times go into the cache so we don't ask twice.

    Parameters:
        gemeinden:   DataFrame with bfs_nr, name, lat, lon
        extra_nrs:   list of BFS numbers that are additionally queried live
        fortschritt: optionally a progress bar (st.progress) from app.py

    Returns: DataFrame with bfs_nr, km, pendel_min, geschaetzt
    """
    # First every municipality gets an estimate; this needs no internet.
    luftlinie = []
    for lat, lon in zip(gemeinden["lat"], gemeinden["lon"]):
        luftlinie.append(haversine_km(ziel_lat, ziel_lon, lat, lon))
    zeiten = pd.DataFrame()
    zeiten["bfs_nr"] = gemeinden["bfs_nr"]
    zeiten["name"] = gemeinden["name"]
    zeiten["lat"] = gemeinden["lat"]
    zeiten["lon"] = gemeinden["lon"]
    zeiten["luftlinie"] = luftlinie
    zeiten["km"] = (zeiten["luftlinie"] * UMWEG).round(1)   # route km for the travel pass (approximation)
    zeiten["pendel_min"] = (PENDEL_A + PENDEL_B * zeiten["luftlinie"]).round()
    zeiten["geschaetzt"] = True

    # Times that are already in the cache (bfs_nr -> minutes)
    ziel = f"{ziel_lat:.4f},{ziel_lon:.4f}"
    con = get_cache_connection()
    cache = pd.read_sql("SELECT bfs_nr, minuten FROM oev_zeiten WHERE ziel = ?", con, params=(ziel,))
    bekannt = {}
    for bfs_nr, minuten in zip(cache["bfs_nr"], cache["minuten"]):
        bekannt[bfs_nr] = minuten

    # We only query live what is not yet in the cache: the nearest municipalities and extra_nrs
    naechste = zeiten.sort_values("luftlinie").head(ANZAHL_LIVE)
    if extra_nrs is not None:
        extra = zeiten[zeiten["bfs_nr"].isin(extra_nrs)]
        naechste = pd.concat([naechste, extra]).drop_duplicates("bfs_nr")
    fehler_hintereinander = 0
    erledigt = 0
    for bfs_nr, name, lat, lon in zip(naechste["bfs_nr"], naechste["name"], naechste["lat"], naechste["lon"]):
        if fehler_hintereinander >= MAX_FEHLER:   # API disrupted: the rest stays estimated
            break
        if bfs_nr not in bekannt:
            minuten = live_oev_minuten(name, lat, lon, ziel)
            if minuten is None:
                fehler_hintereinander = fehler_hintereinander + 1
            else:
                fehler_hintereinander = 0
                bekannt[bfs_nr] = minuten
                with con:
                    con.execute("INSERT INTO oev_zeiten (bfs_nr, ziel, minuten) VALUES (?, ?, ?)",
                                (int(bfs_nr), ziel, minuten))
            time.sleep(PAUSE_SEK)
        erledigt = erledigt + 1
        if fortschritt is not None:
            fortschritt.progress(erledigt / len(naechste))
    con.close()

    # With KEINE_VERBINDUNG the estimate remains
    for index in zeiten.index:
        bfs_nr = zeiten.loc[index, "bfs_nr"]
        if bfs_nr in bekannt and bekannt[bfs_nr] != KEINE_VERBINDUNG:
            zeiten.loc[index, "pendel_min"] = bekannt[bfs_nr] + ZUGANG_MIN
            zeiten.loc[index, "geschaetzt"] = False

    return zeiten[["bfs_nr", "km", "pendel_min", "geschaetzt"]]


def ors_schluessel():
    """Key for openrouteservice from the Streamlit secrets, otherwise None."""
    try:
        return st.secrets["ORS_KEY"]
    except (KeyError, FileNotFoundError):   # secrets.toml or the entry is missing
        return None


def ors_abfrage(ziel_lat, ziel_lon, kandidaten, verkehrsmittel):
    """
    One request to openrouteservice: travel time and road km from all candidates to the workplace.

    Returns: DataFrame with bfs_nr, minuten, km or None on an error
    """
    schluessel = ors_schluessel()
    if schluessel is None:
        return None

    # List of all places. openrouteservice wants [lon, lat], i.e. the other way round from swisstopo.
    # Place number 0 is the workplace, then come the municipalities (number 1, 2, 3 ...).
    orte = [[ziel_lon, ziel_lat]]
    for lat, lon in zip(kandidaten["lat"], kandidaten["lon"]):
        orte.append([lon, lat])

    anfrage = {}
    anfrage["locations"] = orte
    anfrage["sources"] = list(range(1, len(orte)))   # start: all municipalities
    anfrage["destinations"] = [0]                    # destination: only the workplace
    anfrage["metrics"] = ["duration", "distance"]    # time and distance
    anfrage["units"] = "km"

    # POST instead of GET because the list of places is too long for the address bar.
    # The key goes into the header (as in the Yelp example in exercise 7).
    headers = {"Authorization": schluessel}
    try:
        r = requests.post(ORS_URL + ORS_PROFIL[verkehrsmittel], json=anfrage,
                          headers=headers, timeout=ORS_TIMEOUT_SEK)
    except requests.exceptions.RequestException:
        return None
    if r.status_code != 200:
        return None

    # One list per municipality with exactly one value, because there is only one destination
    antwort = r.json()
    zeilen = []
    for bfs_nr, dauer, distanz in zip(kandidaten["bfs_nr"], antwort["durations"], antwort["distances"]):
        if dauer[0] is not None:   # None = no route found, e.g. car-free municipality
            zeilen.append({"bfs_nr": int(bfs_nr), "minuten": dauer[0] / 60, "km": distanz[0]})
    if len(zeilen) == 0:
        return None
    return pd.DataFrame(zeilen)


def route_zeiten(ziel_lat, ziel_lon, gemeinden, verkehrsmittel):
    """
    Travel time and road km by car or bike from each municipality to the workplace.

    Parameters:
        gemeinden:      DataFrame with bfs_nr, lat, lon
        verkehrsmittel: "auto" or "velo"

    Returns: DataFrame with bfs_nr, km, pendel_min, geschaetzt
    """
    # Estimate from the straight-line distance in case openrouteservice doesn't answer
    luftlinie = []
    for lat, lon in zip(gemeinden["lat"], gemeinden["lon"]):
        luftlinie.append(haversine_km(ziel_lat, ziel_lon, lat, lon))
    zeiten = pd.DataFrame()
    zeiten["bfs_nr"] = gemeinden["bfs_nr"]
    zeiten["lat"] = gemeinden["lat"]
    zeiten["lon"] = gemeinden["lon"]
    zeiten["luftlinie"] = luftlinie
    zeiten["km"] = (zeiten["luftlinie"] * UMWEG).round(1)
    zeiten["pendel_min"] = (zeiten["km"] / TEMPO_KMH[verkehrsmittel] * 60).round()
    zeiten["geschaetzt"] = True

    # Only ask openrouteservice if there is nothing in the cache for this workplace yet
    ziel = f"{ziel_lat:.4f},{ziel_lon:.4f}"
    con = get_cache_connection()
    echte = pd.read_sql("SELECT bfs_nr, minuten, km FROM route_cache WHERE ziel = ? AND profil = ?",
                        con, params=(ziel, verkehrsmittel))
    if len(echte) == 0:
        kandidaten = zeiten
        if verkehrsmittel == "velo":
            kandidaten = zeiten[zeiten["luftlinie"] <= VELO_MAX_KM]
        echte = ors_abfrage(ziel_lat, ziel_lon, kandidaten, verkehrsmittel)
        if echte is not None:
            for bfs_nr, minuten, km in zip(echte["bfs_nr"], echte["minuten"], echte["km"]):
                with con:
                    con.execute("INSERT INTO route_cache (bfs_nr, ziel, profil, minuten, km) "
                                "VALUES (?, ?, ?, ?, ?)", (bfs_nr, ziel, verkehrsmittel, minuten, km))
    con.close()

    if echte is not None:
        zeiten = zeiten.set_index("bfs_nr")
        for bfs_nr, minuten, km in zip(echte["bfs_nr"], echte["minuten"], echte["km"]):
            zeiten.loc[bfs_nr, "pendel_min"] = round(minuten)
            zeiten.loc[bfs_nr, "km"] = round(km, 1)
            zeiten.loc[bfs_nr, "geschaetzt"] = False
        zeiten = zeiten.reset_index()

    return zeiten[["bfs_nr", "km", "pendel_min", "geschaetzt"]]


def pendeln_berechnen(ziel_lat, ziel_lon, gemeinden, eingaben, extra_nrs=None, fortschritt=None):
    """
    Commute time and commute costs per year for all municipalities and all chosen means of transport.
    For each municipality we pick the best means of transport (see bestes_verkehrsmittel).

    Parameters:
        eingaben:  dictionary from app.py with verkehrsmittel (list), buerotage, hat_auto,
                   oev_abo and max_pendel
        extra_nrs: BFS numbers for which we definitely query the public transport time live

    Returns: DataFrame with bfs_nr, per means of transport <vm>_min, <vm>_chf, <vm>_geschaetzt
             and for the best one: verkehrsmittel, pendel_min, pendel_chf, geschaetzt
    """
    pendel = pd.DataFrame()
    pendel["bfs_nr"] = gemeinden["bfs_nr"]

    for vm in eingaben["verkehrsmittel"]:
        if vm == "oev":
            zeiten = oev_zeiten(ziel_lat, ziel_lon, gemeinden, extra_nrs, fortschritt)
        else:
            zeiten = route_zeiten(ziel_lat, ziel_lon, gemeinden, vm)

        kosten = []
        for km in zeiten["km"]:
            if vm == "oev":
                kosten.append(oev_kosten(km, eingaben["oev_abo"]))
            elif vm == "auto":
                kosten.append(auto_kosten(km, eingaben["buerotage"], eingaben["hat_auto"]))
            else:
                kosten.append(0)   # cycling costs (almost) nothing

        # Rename columns, e.g. pendel_min -> oev_min, and append them to the table
        spalten = pd.DataFrame()
        spalten["bfs_nr"] = zeiten["bfs_nr"]
        spalten[vm + "_min"] = zeiten["pendel_min"]
        spalten[vm + "_chf"] = kosten
        spalten[vm + "_geschaetzt"] = zeiten["geschaetzt"]
        pendel = pendel.merge(spalten, on="bfs_nr")

    # For each municipality the best means of transport and its values
    beste = []
    for index in pendel.index:
        beste.append(bestes_verkehrsmittel(pendel.loc[index], eingaben["verkehrsmittel"], eingaben["max_pendel"]))
    pendel["verkehrsmittel"] = beste
    minuten = []
    kosten = []
    geschaetzt = []
    for index, vm in zip(pendel.index, beste):
        minuten.append(pendel.loc[index, vm + "_min"])
        kosten.append(pendel.loc[index, vm + "_chf"])
        geschaetzt.append(pendel.loc[index, vm + "_geschaetzt"])
    pendel["pendel_min"] = minuten
    pendel["pendel_chf"] = kosten
    pendel["geschaetzt"] = geschaetzt
    return pendel


def bestes_verkehrsmittel(zeile, verkehrsmittel, max_pendel):
    """
    The cheapest means of transport within the maximum commute time; if none fits, the fastest.

    zeile is a row from pendeln_berechnen with the columns <vm>_min and <vm>_chf.
    """
    # First: the fastest (in case none fits into the maximum commute time)
    schnellstes = verkehrsmittel[0]
    for vm in verkehrsmittel:
        if zeile[vm + "_min"] < zeile[schnellstes + "_min"]:
            schnellstes = vm

    # Then: the cheapest of those that fit into the maximum commute time
    guenstigstes = None
    for vm in verkehrsmittel:
        if zeile[vm + "_min"] <= max_pendel:
            if guenstigstes is None or zeile[vm + "_chf"] < zeile[guenstigstes + "_chf"]:
                guenstigstes = vm

    if guenstigstes is None:
        return schnellstes
    return guenstigstes


# --- Quick test: only runs with "python api.py", not when app.py imports the file ---
if __name__ == "__main__":
    for adresse in ["Bahnhofstrasse 1, Zürich", "Zürich HB", "Wetzikon", "asdfghjkl"]:
        print(adresse, "->", geocode(adresse))   # nonsense should give None, not crash
    print("Zürich-Bern km (approx. 95):", round(haversine_km(47.378, 8.540, 46.949, 7.439), 1))
    print("00d01:12:00 ->", dauer_in_minuten("00d01:12:00"), "minutes (expected 72)")
