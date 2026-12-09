
# AI-Note: This file (README.md) was created by Claude and reviewed by the team

# Wohnort-Finder

Group project in the course *Fundamentals and Methods of Computer Science*, HSG, autumn semester 2026.

## Problem

Anyone with a job in Zürich asks themselves: is it worth moving to Zug or Schwyz? Low taxes don't automatically mean cheap living, because in tax havens the rents are often high. Whether a move pays off depends on your own income, household and commute and cannot be worked out in your head.

For your own situation, the Wohnort-Finder calculates the **total costs per year** (taxes + 12 × rent + commuting) of all 2,110 municipalities and compares them with the current home. From the user's ratings, a machine learning model learns which municipalities suit her.

## Online version

https://wohnort-finder-nxneawrccfyd3vs6d9ymue.streamlit.app 

## Run locally

```
python -m venv ~/venvs/wohnort
source ~/venvs/wohnort/bin/activate      # Windows: %USERPROFILE%\venvs\wohnort\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The database `data/wohnort.db` is already in the project. Only if you want to rebuild it from the raw data:

```
python scripts/grenzen_aufbereiten.py    # municipal boundaries as of 2026
python scripts/build_db.py               # builds data/wohnort.db
```

For car and bike the app needs a key from openrouteservice in `.streamlit/secrets.toml` (`ORS_KEY = "..."`). Without a key it estimates the times from the straight-line distance.

## Structure

| File | Content |
| --- | --- |
| `app.py` | Streamlit interface: inputs, rating, result |
| `data.py` | Access to the SQLite database, fixed cost values |
| `api.py` | swisstopo, transport.opendata.ch and openrouteservice; commute time and commute costs |
| `model.py` | k-means (selection for rating) and logistic regression (what suits me?) |
| `charts.py` | Charts with matplotlib |
| `style.css` | Look of our own HTML building blocks (step indicator, cards, tables) |
| `scoring.py` | Total costs per municipality |
| `scripts/grenzen_aufbereiten.py` | adapts the municipal boundaries to the municipalities 2026 |
| `scripts/build_db.py` | builds the database from `data/raw/` |
| `scripts/steuern_laden.py` | loaded the tax data once from the ESTV |
| `scripts/pendel_kalibrieren.py` | determines the estimation formula for the public transport time |

## Data sources

All data is public and free. The original files are stored unchanged in `data/raw/`. Details on each file and on the cost assumptions: `data/raw/QUELLEN.md`.

| Data | Source | Use |
| --- | --- | --- |
| List of municipalities with canton and municipality type | BFS, official register of municipalities, as of 01.01.2026 | List of the 2,110 municipalities |
| Income tax (federal, cantonal, municipal) | ESTV tax calculator, tax year 2026 | Taxes per municipality, 3 household types, 6 incomes |
| Average rent by canton and by municipality type | BFS, structural survey, data 2024 | Estimate of the rent per municipality |
| Generalised municipal boundaries | BFS, as of 01.01.2025, adapted to 2026 | Coordinates of the municipalities |
| Address search | swisstopo SearchServer (live) | Coordinates of the workplace |
| Public transport connections | transport.opendata.ch (live) | Public transport time for the 50 nearest municipalities and all municipalities the app shows |
| Travel time car and bike | openrouteservice, Matrix API (live) | Car and bike time, road km |
| Prices route pass and GA | Alliance SwissPass, tariff T650 (01.06.2026) | Public transport costs per year |
| Cost per kilometre car | TCS 2026 | Car costs per year |

**How we calculate**

- **Taxes:** The database contains 6 income levels. For an income in between, `data.get_tax()` uses the rule of three.
- **Rents:** The BFS does not publish rents per municipality. We estimate: cantonal rent × (rent of the municipality type / rent Switzerland).
- **Commute time:** Public transport live from the timetable (Monday 07:30) plus 5 minutes to the stop, for the 50 nearest municipalities, the 10 for rating and the top 10; all others estimated from the straight-line distance. Car and bike from openrouteservice.
- **Commuting costs:** Public transport depending on the chosen pass: annual or monthly route pass from a price table, GA, or 0 CHF if the GA already exists. Car = km × 2 × office days × 46 weeks × 74 Rp. (or 28 Rp. if the car already exists). Bike = 0 CHF. For each municipality the cheapest means of transport that fits into the maximum commute time counts.

## Machine learning

We use scikit-learn with two learning types from the course:

1. **Clustering (k-means):** The municipalities within the maximum commute time are divided into 10 groups by taxes, rent, commuting costs and commute time. From each group the app shows the municipality closest to the group centre. This way the user rates municipalities that are as different as possible.
2. **Classification (logistic regression):** The user rates the municipalities with «like» (1) or «don't like» (0). The model learns from this and predicts for all municipalities how likely she is to like them («Matches you in %»). The absolute values of the coefficients show how important taxes, rent, commuting costs and commute time are to her, the sign shows the direction (e.g. «low taxes»).

Before training, the features are standardised (`StandardScaler`) so that franc amounts and minutes are comparable. With fewer than 6 ratings or without at least one «like» and one «don't like» the app trains no model and sorts by costs only.

## Use of GenAI

We used Claude as an aid in three ways. First, for the design: Claude wrote large parts of the CSS for our layout, which we then adjusted. Second, to generate and review code: it helped us write and simplify functions and pointed out bugs.
Third, finding the tax data. The Federal Tax Administration has no public API, only a tax calculator website. We couldn't find a way to get data for all 2,110 municipalities. Claude showed us that the website loads its map from an internal interface, and which fields the request needs. But we checked everything ourselves

## Tools
For collaboration we used GitHub as well as Jira Project Management to keep track of the outstanding tasks and deliverables