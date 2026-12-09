"""
app.py Streamlit interface of the Wohnort-Finder (work package 5)
AI note: Claude (Anthropic) helped us structuring the code and troubleshoot -> reviewed and adapted by the team
The HTML building blocks (step indicator, cards, tables) and their design in style.css -> Claude was partly used for this

Flow in four steps:
1. Your situation:   income, household, flat, current home, workplace
2. Your commute:     means of transport, office days, travel pass, maximum commute time -> Calculate
3. Rate:             ten municipalities with «like» / «don't like», the ML model learns from this
4. Result:           ranking, charts and map

Important about Streamlit: on every click this whole file runs again from top to bottom.
What we need to remember (step, inputs, results, model) is therefore kept in st.session_state
"""

from pathlib import Path

import pandas as pd
import streamlit as st

from api import geocode, ors_schluessel, pendeln_berechnen
from charts import chf, gewichte_chart, kosten_chart, scatter_chart
from data import HAUSHALTE, OEV_ABOS, get_municipalities, get_rent, get_tax
from model import ANZAHL_BEWERTEN, MERKMALE, MIN_BEWERTUNGEN, gewichte, score_all, select_for_rating, train_model
from scoring import gesamtkosten

st.set_page_config(page_title="Wohnort-Finder", page_icon=":material/home:")

SCHRITTE = ["Situation", "Commute", "Rate", "Result"]
HAUSHALT_TEXT = {
    "ledig": "Single, no children",
    "verheiratet": "Married, no children",
    "verheiratet_2_kinder": "Married, 2 children",
}
VM_TEXT = {"oev": "Public transport", "auto": "Car", "velo": "Bike"}
ANZAHL_TOP = 10
ANZAHL_TIEFSTE_STEUERN = 20   # for the sentence below the scatter plot
# Default values on first opening (Zürich = BFS number 261)
STANDARD = {
    "einkommen": 100000, "haushalt": "ledig", "zimmer": 3, "heute_nr": 261, "arbeitsort": "Zürich HB",
    "verkehrsmittel": ["oev", "auto", "velo"], "buerotage": 5, "hat_auto": False,
    "oev_abo": "guenstigstes", "max_pendel": 45,
}

# CSS for our own HTML building blocks (design partly developed with Claude)
CSS = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
st.html(f"<style>{CSS}</style>")


# Helper functions
def gehe_zu(schritt):
    """Switches to another step and reloads the page."""
    st.session_state["schritt"] = schritt
    st.rerun()


def schritte_anzeigen(aktuell):
    """Step indicator at the top: four bars; completed ones black, the current one red, later ones grey."""
    teile = []
    for nr in range(1, len(SCHRITTE) + 1):
        titel = SCHRITTE[nr - 1]
        if nr < aktuell:
            klasse = "schritt fertig"
        elif nr == aktuell:
            klasse = "schritt aktiv"
        else:
            klasse = "schritt"
        teile.append(f'<span class="{klasse}"><span class="nr">{nr}</span>{titel}</span>')
    st.html('<div class="schritte">' + "".join(teile) + "</div>")


def unterschied(neu, heute, einheit):
    """Difference to today as HTML; less is better (class «besser»), more is «schlechter»."""
    differenz = neu - heute
    if round(differenz) == 0:
        return '<span class="klein">same</span>'
    if differenz < 0:
        return f'<span class="besser">-{chf(-differenz)} {einheit}</span>'
    return f'<span class="schlechter">+{chf(differenz)} {einheit}</span>'


def arbeitsweg_text(zeile):
    """For example «24 min Public transport» or «approx. 41 min Public transport» if the time is estimated."""
    text = f"{chf(zeile['pendel_min'])} min {VM_TEXT[zeile['verkehrsmittel']]}"
    if zeile["geschaetzt"]:
        text = "approx. " + text
    return text


def karte_html(g, heute, bewertung):
    """A municipality as a card: its values and the difference to the current home."""
    klasse = "karte"
    if bewertung == 1:
        klasse = "karte gefaellt"
    elif bewertung == 0:
        klasse = "karte gefaellt-nicht"
    zeilen = [
        ("Taxes per year", chf(g["steuer_chf"]), unterschied(g["steuer_chf"], heute["steuer_chf"], "")),
        ("Rent per month", chf(g["miete_chf"]), unterschied(g["miete_chf"], heute["miete_chf"], "")),
        ("Commute", arbeitsweg_text(g), unterschied(g["pendel_min"], heute["pendel_min"], "min")),
        ("Commuting per year", chf(g["pendel_chf"]), unterschied(g["pendel_chf"], heute["pendel_chf"], "")),
    ]
    html = f'<div class="{klasse}"><div class="kopf"><span class="name">{g["name"]}</span>'
    html += f'<span class="kanton">Canton {g["kanton"]}</span></div><table>'
    for titel, wert, diff in zeilen:
        html += f'<tr><td>{titel}</td><td class="wert">{wert}</td><td class="diff">{diff}</td></tr>'
    html += (f'<tr class="total"><td>Total per year</td><td class="wert">{chf(g["gesamtkosten"])}</td>'
             f'<td class="diff">{unterschied(g["gesamtkosten"], heute["gesamtkosten"], "")}</td></tr>')
    html += "</table></div>"
    return html


def tabelle_html(kopf, zeilen, summe_zeile=None, klasse="tabelle"):
    """Simple HTML table. kopf: list of column names, zeilen: list of lists (HTML allowed)."""
    html = f'<table class="{klasse}"><tr>'
    for spalte in kopf:
        html += f"<th>{spalte}</th>"
    html += "</tr>"
    for i in range(len(zeilen)):
        if i == summe_zeile:
            html += '<tr class="summe">'
        else:
            html += "<tr>"
        for zelle in zeilen[i]:
            html += f"<td>{zelle}</td>"
        html += "</tr>"
    return html + "</table>"


def alles_berechnen(eingaben, gemeinden, extra_nrs=None):
    """
    Taxes, rent, commuting and total costs for all municipalities.

    extra_nrs: municipalities for which we definitely query the public transport time live (the ones shown)
    Returns: DataFrame with one row per municipality
    """
    ziel_lat, ziel_lon, _ = eingaben["ort"]

    # The API queries take about a minute the first time, hence a progress bar
    balken = st.progress(0.0, text="Calculating commutes to your workplace …")
    pendel = pendeln_berechnen(ziel_lat, ziel_lon, gemeinden, eingaben, extra_nrs, balken)
    balken.empty()

    df = gemeinden.merge(get_tax(eingaben["einkommen"], eingaben["haushalt"]), on="bfs_nr")
    df = df.merge(get_rent(eingaben["zimmer"]), on="bfs_nr")
    df = df.merge(pendel, on="bfs_nr")
    df["gesamtkosten"] = gesamtkosten(df)

    # Comparison with the current home: positive savings = cheaper than today
    heute = df[df["bfs_nr"] == eingaben["heute_nr"]].iloc[0]
    df["ersparnis"] = heute["gesamtkosten"] - df["gesamtkosten"]
    return df


def kandidaten_waehlen(df, eingaben):
    """Municipalities within the maximum commute time, without the current home."""
    passt = (df["pendel_min"] <= eingaben["max_pendel"]) & (df["bfs_nr"] != eingaben["heute_nr"])
    return df[passt].copy()


def rangliste_berechnen(df, eingaben, modell):
    """Ranking: with a model by «matches you», otherwise only by total costs."""
    kandidaten = kandidaten_waehlen(df, eingaben)
    if modell is None:
        return kandidaten.sort_values("gesamtkosten")
    modell_lr, skalierer = modell
    kandidaten["passt"] = score_all(modell_lr, skalierer, kandidaten)
    # First by «matches you», if tied the cheaper municipality first
    return kandidaten.sort_values(["passt", "gesamtkosten"], ascending=[False, True])



# Start: load data, prepare state, title
gemeinden = get_municipalities()
# Dictionary BFS number -> municipality name, e.g. 261 -> "Zürich"
namen = {}
for nr, name in zip(gemeinden["bfs_nr"], gemeinden["name"]):
    namen[nr] = name
nummern = list(namen.keys())

if "schritt" not in st.session_state:
    st.session_state["schritt"] = 1
    st.session_state["eingaben"] = STANDARD.copy()
schritt = st.session_state["schritt"]
e = st.session_state["eingaben"]

st.title("Wohnort-Finder")
if schritt == 1:
    st.write(
        "Is moving worth it? Low taxes don't automatically mean cheap living: in tax havens the rents are "
        "often high. For your situation we calculate what each of the 2,110 Swiss municipalities costs you "
        "per year: taxes, rent and commute."
    )
schritte_anzeigen(schritt)


# Page «Situation» (schritt == 1)
if schritt == 1:
    st.header("Your situation")
    with st.form("situation", border=False):
        links, rechts = st.columns(2)
        einkommen = links.number_input("Gross income per year (CHF)", min_value=50000, max_value=300000,
                                       value=e["einkommen"], step=5000)
        haushalt = rechts.selectbox("Household", HAUSHALTE, index=HAUSHALTE.index(e["haushalt"]),
                                    format_func=lambda h: HAUSHALT_TEXT[h])
        zimmer = links.slider("Rooms", 1, 6, e["zimmer"], help="6 means 6 or more rooms")
        heute_nr = rechts.selectbox("Where do you live today?", nummern, index=nummern.index(e["heute_nr"]),
                                    format_func=lambda nr: namen[nr])
        arbeitsort = st.text_input("Where do you work?", e["arbeitsort"], help="Address or place in Switzerland")
        weiter = st.form_submit_button("Continue to commute", type="primary")

    if weiter:
        ort = geocode(arbeitsort)
        if ort is None:
            st.error("We can't find this workplace. Enter an address or a place in Switzerland.")
        else:
            e.update({"einkommen": einkommen, "haushalt": haushalt, "zimmer": zimmer, "heute_nr": heute_nr,
                      "arbeitsort": arbeitsort, "ort": ort})
            gehe_zu(2)


# Page «Commute» (schritt == 2): inputs, then calculate everything
elif schritt == 2:
    st.header("Your commute")
    st.caption(f"Workplace: {e['ort'][2]}")
    with st.form("arbeitsweg", border=False):
        verkehrsmittel = st.multiselect("Which means of transport are an option for you?", list(VM_TEXT),
                                        default=e["verkehrsmittel"], format_func=lambda vm: VM_TEXT[vm],
                                        help="For each municipality we take the cheapest one that fits "
                                             "your maximum commute time.")
        links, rechts = st.columns(2)
        buerotage = links.slider("Office days per week", 1, 5, e["buerotage"], help="Important for the car costs")
        max_pendel = rechts.slider("Maximum commute time per trip (min)", 10, 90, e["max_pendel"], step=5)
        abos = list(OEV_ABOS)
        oev_abo = links.selectbox("Public transport pass", abos, index=abos.index(e["oev_abo"]),
                                  format_func=lambda a: OEV_ABOS[a])
        rechts.write("")   # small gap so the checkbox is level with the selection
        hat_auto = rechts.checkbox("I already have a car", e["hat_auto"],
                                   help="Then only fuel, maintenance and tyres count (28 instead of 74 Rp. per km)")
        zurueck_spalte, weiter_spalte = st.columns(2)
        zurueck = zurueck_spalte.form_submit_button("Back", icon=":material/arrow_back:")
        berechnen = weiter_spalte.form_submit_button("Calculate", type="primary")

    if zurueck:
        gehe_zu(1)
    if berechnen:
        if len(verkehrsmittel) == 0:
            st.error("Choose at least one means of transport.")
            st.stop()
        e.update({"verkehrsmittel": verkehrsmittel, "buerotage": buerotage, "max_pendel": max_pendel,
                  "oev_abo": oev_abo, "hat_auto": hat_auto})
        df = alles_berechnen(e, gemeinden)
        kandidaten = kandidaten_waehlen(df, e)
        if len(kandidaten) < ANZAHL_BEWERTEN:
            st.error("Too few municipalities lie within your maximum commute time. Increase it.")
            st.stop()
        # k-means picks ten different municipalities; for these we fetch real public transport times
        auswahl = select_for_rating(kandidaten)
        df = alles_berechnen(e, gemeinden, extra_nrs=auswahl)
        # New calculation: delete old ratings and old model
        st.session_state["df"] = df
        st.session_state["auswahl"] = auswahl
        st.session_state["bewertungen"] = {}
        st.session_state["modell"] = None
        st.session_state["top_geprueft"] = False
        gehe_zu(3)


# Page «Rate» (schritt == 3): provides the training data for the model
elif schritt == 3:
    df = st.session_state["df"]
    bewertungen = st.session_state["bewertungen"]   # Dictionary bfs_nr -> 1 (like) or 0
    heute = df[df["bfs_nr"] == e["heute_nr"]].iloc[0]

    st.header("Which municipalities do you like?")
    st.write(
        "A k-means model has picked ten municipalities that are as different as possible: cheap or expensive, "
        "close or far. Rate them. From this, a logistic regression learns what matters to you. "
        f"It needs at least {MIN_BEWERTUNGEN} ratings, including at least one «like» and one "
        "«don't like»."
    )
    st.html(f'<div class="referenz"><div class="titel">For comparison: today</div>'
            f'<b>{heute["name"]}</b> · Total {chf(heute["gesamtkosten"])} CHF per year · '
            f'Commute {arbeitsweg_text(heute)}</div>')

    # Cards in two columns. The answer is stored in the dictionary bewertungen.
    auswahl = df[df["bfs_nr"].isin(st.session_state["auswahl"])]
    spalten = st.columns(2)
    for i, nr in enumerate(auswahl["bfs_nr"]):
        g = auswahl[auswahl["bfs_nr"] == nr].iloc[0]
        with spalten[i % 2]:
            st.html(karte_html(g, heute, bewertungen.get(nr)))
            knopf_ja, knopf_nein = st.columns(2)
            if knopf_ja.button("Like", key=f"ja_{nr}", icon=":material/thumb_up:", width="stretch",
                               type="primary" if bewertungen.get(nr) == 1 else "secondary"):
                bewertungen[nr] = 1
                st.rerun()
            if knopf_nein.button("Don't like", key=f"nein_{nr}", icon=":material/thumb_down:", width="stretch",
                                 type="primary" if bewertungen.get(nr) == 0 else "secondary"):
                bewertungen[nr] = 0
                st.rerun()

    st.write(f"**{len(bewertungen)} of {len(auswahl)} rated**")
    zurueck_spalte, weiter_spalte = st.columns(2)
    if zurueck_spalte.button("Back", icon=":material/arrow_back:"):
        gehe_zu(2)
    if weiter_spalte.button("Show result", type="primary"):
        # Training data: the features of the rated municipalities and the answer (1 or 0)
        bewertete_nrs = list(bewertungen.keys())
        bewertet = df.set_index("bfs_nr").loc[bewertete_nrs, MERKMALE]
        bewertet["gefaellt"] = list(bewertungen.values())
        st.session_state["modell"] = train_model(bewertet)
        st.session_state["top_geprueft"] = False   # new ranking: check the top 10 live again
        gehe_zu(4)


# Page «Result» (schritt == 4)
else:
    df = st.session_state["df"]
    modell = st.session_state["modell"]

    # Once: fetch real public transport times for the top 10 and recalculate
    if not st.session_state["top_geprueft"]:
        top_nrs = list(rangliste_berechnen(df, e, modell)["bfs_nr"].head(ANZAHL_TOP))
        df = alles_berechnen(e, gemeinden, extra_nrs=st.session_state["auswahl"] + top_nrs)
        st.session_state["df"] = df
        st.session_state["top_geprueft"] = True

    heute = df[df["bfs_nr"] == e["heute_nr"]].iloc[0]
    rangliste = rangliste_berechnen(df, e, modell)
    top = rangliste.head(ANZAHL_TOP)
    top5_nrs = list(top["bfs_nr"].head(5))
    beste = top.iloc[0]

    st.header("Your result")
    if "auto" in e["verkehrsmittel"] or "velo" in e["verkehrsmittel"]:
        if ors_schluessel() is None:
            st.warning("No key for openrouteservice found: car and bike times are only "
                       "estimated from the straight-line distance.")

    # --- Result box: the most important statement first ---
    if beste["ersparnis"] > 0:
        aussage = f"saves you {chf(beste['ersparnis'])} CHF per year"
    else:
        aussage = f"costs you {chf(-beste['ersparnis'])} CHF more per year"
    zusatz = f"compared to {heute['name']}, with a commute of {arbeitsweg_text(beste)} instead of {arbeitsweg_text(heute)}."
    if modell is not None:
        zusatz += f" According to the model it matches your ratings by {chf(beste['passt'])} %."
    st.html(f'<div class="ergebnis"><div class="titel">Rank 1 for you</div>'
            f'<div class="gross">{beste["name"]} {aussage}</div><div class="zusatz">{zusatz}</div></div>')

    # --- Comparison today vs. rank 1 (lecturer's suggestion: values side by side) ---
    st.subheader(f"{heute['name']} and {beste['name']} compared")
    vergleich = [
        ["Taxes per year", chf(heute["steuer_chf"]), chf(beste["steuer_chf"]),
         unterschied(beste["steuer_chf"], heute["steuer_chf"], "CHF")],
        ["Rent per year", chf(12 * heute["miete_chf"]), chf(12 * beste["miete_chf"]),
         unterschied(12 * beste["miete_chf"], 12 * heute["miete_chf"], "CHF")],
        ["Commuting per year", chf(heute["pendel_chf"]), chf(beste["pendel_chf"]),
         unterschied(beste["pendel_chf"], heute["pendel_chf"], "CHF")],
        ["Total per year", chf(heute["gesamtkosten"]), chf(beste["gesamtkosten"]),
         unterschied(beste["gesamtkosten"], heute["gesamtkosten"], "CHF")],
        ["Commute per trip", arbeitsweg_text(heute), arbeitsweg_text(beste),
         unterschied(beste["pendel_min"], heute["pendel_min"], "min")],
    ]
    st.html(tabelle_html(["", f"{heute['name']} (today)", beste["name"], "Difference"], vergleich,
                         summe_zeile=3))

    # --- What the model has learned ---
    st.subheader("What matters to you")
    if modell is None:
        st.info(f"No model: it needs at least {MIN_BEWERTUNGEN} ratings with at least one "
                "«like» and one «don't like». The ranking is therefore sorted by costs only.")
    else:
        gelernt = gewichte(modell[0])
        wichtigstes = gelernt[0]
        for g in gelernt:
            if g["prozent"] > wichtigstes["prozent"]:
                wichtigstes = g
        st.write(f"From your {len(st.session_state['bewertungen'])} ratings the logistic regression has "
                 f"learned: what matters most to you is **{wichtigstes['text'][0].lower() + wichtigstes['text'][1:]}**. The percentages show "
                 "how strongly each feature explains your ratings.")
        st.pyplot(gewichte_chart(gelernt))

    # --- Ranking ---
    st.subheader(f"Your top {ANZAHL_TOP}")
    kopf = ["", "Municipality", "Total per year", "vs. today", "Commute"]
    if modell is not None:
        kopf.append("Matches you")
    zeilen = []
    for platz, (index, g) in enumerate(top.iterrows(), start=1):
        zeile = [platz, f"{g['name']} <span class='klein'>{g['kanton']}</span>", chf(g["gesamtkosten"]),
                 unterschied(g["gesamtkosten"], heute["gesamtkosten"], ""), arbeitsweg_text(g)]
        if modell is not None:
            zeile.append(f"{chf(g['passt'])} %")
        zeilen.append(zeile)
    st.html(tabelle_html(kopf, zeilen, klasse="tabelle rangliste"))
    if modell is not None:
        st.caption("Sorted by «Matches you» (probability from the model), if tied by costs. "
                   "«approx.» = time estimated from the straight-line distance, not from the timetable or route planner.")

    st.subheader("What makes up the costs?")
    st.pyplot(kosten_chart(df, e["heute_nr"], top5_nrs))

    # --- Scatter plot (lecturer's suggestion) with a statement from the data ---
    st.subheader("Low taxes, high rent?")
    tiefste = df.nsmallest(ANZAHL_TIEFSTE_STEUERN, "steuer_chf")
    mehr_miete = tiefste["miete_chf"].mean() - df["miete_chf"].mean()
    st.write(f"In the {ANZAHL_TIEFSTE_STEUERN} municipalities with the lowest taxes, rent is on average "
             f"{chf(mehr_miete)} CHF per month higher than the Swiss average. A tax haven therefore only "
             "pays off from a higher income.")
    st.pyplot(scatter_chart(df, e["heute_nr"], top5_nrs))
    plaetze = []
    for platz in range(len(top5_nrs)):
        plaetze.append(f"{platz + 1} {namen[top5_nrs[platz]]}")
    st.caption(" · ".join(plaetze) + f" · Star: {heute['name']} (today)")

    # --- Map with st.map: top 10 red, current home black, workplace grey ---
    st.subheader("Where are your top 10?")
    breiten = list(top["lat"]) + [heute["lat"], e["ort"][0]]
    laengen = list(top["lon"]) + [heute["lon"], e["ort"][1]]
    farben = ["#d52b1e"] * len(top) + ["#111111", "#6b6b6b"]
    karte = pd.DataFrame({"lat": breiten, "lon": laengen, "farbe": farben})
    st.map(karte, latitude="lat", longitude="lon", color="farbe", size=700)
    st.caption("Red: your top 10 · Black: current home · Grey: workplace")

    zurueck_spalte, neu_spalte = st.columns(2)
    if zurueck_spalte.button("Rate again", icon=":material/arrow_back:"):
        gehe_zu(3)
    if neu_spalte.button("Change inputs", icon=":material/edit:"):
        gehe_zu(1)

    st.caption(
        "Sources and assumptions: taxes ESTV, tax year 2026, without church tax. Rents estimated from "
        "BFS averages per canton and municipality type. Public transport: timetable (transport.opendata.ch) plus 5 min "
        "to the stop; travel pass according to tariff T650 or GA. Car and bike: openrouteservice; car costs TCS 2026. "
        "Details in data/raw/QUELLEN.md."
    )
