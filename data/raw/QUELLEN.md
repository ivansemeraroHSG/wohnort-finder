# Data sources

Downloads as of: 20.11.2026

| File | Content | Source | Link | As of |
| --- | --- | --- | --- | --- |
| gemeinden_2026.csv | List of municipalities with canton, district, municipality type (GDETYP2020_9) and further spatial divisions | BFS, official register of municipalities (REST API) | https://www.agvchapp.bfs.admin.ch/api/communes/levels?date=01-01-2026 | 01.01.2026 |
| steuern_2026.csv | Income tax (federal, cantonal, municipal) of all municipalities for 3 household types and 6 incomes | ESTV tax calculator, unofficial interface, loaded with scripts/steuern_laden.py | https://swisstaxcalculator.estv.admin.ch/#/taxburden/income-wealth-tax | Tax year 2026 |
| mieten_pro_kanton.xlsx | Average monthly rent by number of rooms and canton (T 09.03.03.01) | BFS, structural survey | https://statistik.admin.ch/de/asset/36398431 | Data up to 2024, published 05.03.2026 |
| mieten_pro_gemeindetyp.xlsx | Average monthly rent by number of rooms and municipality type (T 09.03.03.16) | BFS, structural survey | https://statistik.admin.ch/de/asset/36398494 | Data up to 2024, published 05.03.2026 |
| gemeindegrenzen/Communes_K4_20250101_4326.geojson | Municipal boundaries, generalised (K4), WGS84 | BFS, generalised municipal boundaries | https://statistik.admin.ch/en/asset/34367751 | 01.01.2025 |

## Settings tax data

- Household types: single without children; married, one income, without children; married, one income, 2 children
- Income (gross): 50,000 / 75,000 / 100,000 / 150,000 / 200,000 / 300,000 CHF
- No denomination (without church tax), income tax only
- The ESTV offers no official API. We use the website's interface once when building the database, not live in the app.

## Known limitations

- The BFS does not provide rents per municipality, only by canton and municipality type. scripts/build_db.py estimates the rent per municipality: cantonal rent × (rent of the municipality type / rent Switzerland). For 1-room flats in Appenzell Innerrhoden the cantonal value is missing (BFS: "X"), there the value of the municipality type applies.
- The rent table by municipality type uses the municipality typology 2012 and combines the 9 types into 5 groups. Our list of municipalities uses the typology 2020 (GDETYP2020_9). Assignment via the first digit of the code (1x = urban, 2x = periurban, 3x = rural).
- The municipal boundaries are as of 01.01.2025, the list of municipalities as of 01.01.2026. 14 municipalities have merged or (Moutier) changed canton; scripts/grenzen_aufbereiten.py assigns their areas to the municipalities 2026 (result: data/gemeindegrenzen_2026.geojson).
- The rents are average values of all existing tenancies (net, without additional costs), not current asking rents.

## Cost assumptions for commuting (in data.py, no file)

| Value | Source | As of |
| --- | --- | --- |
| Annual route pass 2nd class as a price table (`OEV_PREISE` in data.py): up to 5 km 684 CHF, up to 10 km 999 CHF … up to 120 km 3,717 CHF. Calculated from the base price of 17.22 CHF per km and month with the tariff's graduation; annual pass = 9 monthly prices | Alliance SwissPass, tariff T650 «Tarif für Streckenabonnemente», section 4.1 | Edition 01.06.2026 |
| GA adults 2nd class: 4,095 CHF (for routes over 120 km) | Alliance SwissPass / Price Supervisor, press release 04.08.2026 | from 13.12.2026 |
| Car: 74 Rp. per km in total; variable costs 4,135 CHF at 15,000 km per year (= 28 Rp. per km if the car already exists) | TCS, cost per kilometre 2026 | 06.01.2026 |
| 46 working weeks per year | own assumption (52 weeks minus holidays and public holidays) | – |

- The table calculates in levels: a route of 12 km costs as much as 15 km. This is slightly less accurate than the tariff, but simpler.
- The pass prices apply per railway kilometre. For this we use the estimated road distance (straight-line distance × 1.35).
- Network passes (e.g. ZVV, Ostwind) can be cheaper than the route pass in agglomerations. The app uniformly uses the route pass so that all municipalities are treated equally.
