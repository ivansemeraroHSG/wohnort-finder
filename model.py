"""
model.py Machine learning (work package 3).

Two models with scikit-learn (as in exercise 5: prepare data, choose learning type, train):

1. Clustering with k-means (without labels):
   Divides the municipalities into 10 groups, e.g. «cheap and far» or «expensive and close»
   From each group we show the user one municipality to rate. This way she rates
   municipalities that are as different as possible

2. Classification with logistic regression (with labels):
   The user rates the municipalities with «like» (1) or «don't like» (0)
   From this the model learns which features matter to her, and predicts for all
   other municipalities how likely she is to like them
"""

from sklearn.cluster import KMeans
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

# Features from which the models learn
MERKMALE = ["steuer_chf", "miete_chf", "pendel_chf", "pendel_min"]
MERKMAL_TEXT = {"steuer_chf": "Taxes", "miete_chf": "Rent", "pendel_chf": "Commuting costs",
                "pendel_min": "Commute time"}
# Text for the direction: (with a negative coefficient, with a positive coefficient)
RICHTUNG_TEXT = {
    "steuer_chf": ("Low taxes", "Higher taxes"),
    "miete_chf": ("Low rent", "Higher rent (e.g. central location)"),
    "pendel_chf": ("Low commuting costs", "Higher commuting costs"),
    "pendel_min": ("Short commute", "Longer commute (e.g. living in the countryside)"),
}

# This many municipalities are shown for rating
ANZAHL_BEWERTEN = 10

# With fewer ratings we don't train the model (too uncertain)
MIN_BEWERTUNGEN = 6


def select_for_rating(df):
    """
    Uses k-means to pick ANZAHL_BEWERTEN municipalities that are as different as possible.

    Parameters:
        df: municipalities with bfs_nr and the MERKMALE (already filtered by max. commute time)

    Returns: list with the bfs_nr of the selected municipalities
    """
    # Standardise: bring taxes (thousands of CHF) and minutes (dozens) to the same scale,
    # otherwise the large franc amounts would determine everything.
    werte = StandardScaler().fit_transform(df[MERKMALE])

    # k-means divides the municipalities into ANZAHL_BEWERTEN groups (clusters).
    # random_state=0: the same groups on every start
    kmeans = KMeans(n_clusters=ANZAHL_BEWERTEN, n_init=10, random_state=0)
    kmeans.fit(werte)

    # Take the most typical municipality from each group: the one closest to the
    # centre of the group. kmeans.transform() gives the distance of each municipality
    # to each centre (one column per group).
    df = df.copy()   # copy so we don't change the table from app.py
    df["gruppe"] = kmeans.labels_
    abstaende = kmeans.transform(werte)
    df["abstand"] = abstaende.min(axis=1)   # distance to the centre of its own group
    auswahl = []
    for gruppe in range(ANZAHL_BEWERTEN):
        gemeinden_der_gruppe = df[df["gruppe"] == gruppe].sort_values("abstand")
        auswahl.append(int(gemeinden_der_gruppe["bfs_nr"].iloc[0]))
    return auswahl


def train_model(bewertet):
    """
    Trains the logistic regression on the user's ratings.

    Parameters:
        bewertet: DataFrame with the MERKMALE and the column "gefaellt" (1 or 0)

    Returns: (modell, skalierer) or None if the model cannot be trained
    """
    # Too few ratings: the model would be pure chance
    if len(bewertet) < MIN_BEWERTUNGEN:
        return None
    # The model needs both classes: at least one «like» and one «don't like»
    if bewertet["gefaellt"].nunique() < 2:
        return None

    # Standardise features (same as with k-means) and train the model
    skalierer = StandardScaler()
    x = skalierer.fit_transform(bewertet[MERKMALE])
    y = bewertet["gefaellt"]
    modell = LogisticRegression()
    modell.fit(x, y)
    return (modell, skalierer)


def score_all(modell, skalierer, df):
    """
    Probability (0 to 100) that the user likes a municipality.

    predict_proba gives two values per municipality: [P(don't like), P(like)].
    We take the second value (column 1) and convert it into percent.
    """
    x = skalierer.transform(df[MERKMALE])
    wahrscheinlichkeit = modell.predict_proba(x)[:, 1]
    return (wahrscheinlichkeit * 100).round()


def gewichte(modell):
    """
    How important is each feature for the user, and in which direction?

    The logistic regression has one coefficient per feature. The larger the
    absolute value, the more strongly the feature influences the decision. The sign
    shows the direction: negative means «less is better» (e.g. low taxes).

    Returns: list with one dictionary per feature, e.g.
             {"merkmal": "Taxes", "prozent": 20, "text": "Low taxes"}
    """
    koeffizienten = modell.coef_[0]
    summe = 0
    for wert in koeffizienten:
        summe = summe + abs(wert)

    liste = []
    for i in range(len(MERKMALE)):
        merkmal = MERKMALE[i]
        if summe == 0:
            prozent = 0
        else:
            prozent = round(abs(koeffizienten[i]) / summe * 100)
        if koeffizienten[i] < 0:
            text = RICHTUNG_TEXT[merkmal][0]   # less is liked better
        else:
            text = RICHTUNG_TEXT[merkmal][1]   # more is liked better
        liste.append({"merkmal": MERKMAL_TEXT[merkmal], "prozent": prozent, "text": text})
    return liste
