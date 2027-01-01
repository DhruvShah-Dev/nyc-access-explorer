# NYC Access Explorer

[![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB.svg)](requirements.txt)
[![Streamlit](https://img.shields.io/badge/app-Streamlit-FF4B4B.svg)](app/streamlit_app.py)
[![GeoPandas](https://img.shields.io/badge/GIS-GeoPandas-139C5A.svg)](src/build.py)
[![OpenStreetMap](https://img.shields.io/badge/streets-OpenStreetMap-7EBC6F.svg)](src/streets.py)
[![Code: MIT](https://img.shields.io/badge/code-MIT-555555.svg)](LICENSE)
[![DuckDB](https://img.shields.io/badge/timetables-DuckDB-FFF000.svg)](src/gtfs.py)

**Which New York City neighborhoods are far from the places they need most, and where would one more help the most people?**

The app maps 80,450 places of 42 kinds and works out how long every census tract takes to reach each kind, on foot or by subway and bus. It combines those times with Census and health data to show where a gap matters. All of it comes from public data.

[Findings](#findings) | [The seven views](#the-seven-views) | [Run it](#run-it) | [How it works](#how-it-works) | [Sources](#sources) | [Known limits](#known-limits) | [Terms and licenses](#terms-and-licenses)

> An independent project for learning and early planning, not affiliated with any agency. Not for emergencies (call 911), medical or legal advice, or decisions about a person. See the [terms](TERMS.md).

![NYC Access Explorer. A map of New York City shaded by walking time to the nearest hospital, with 62 hospitals marked.](docs/images/cover.png)

## Findings

- **2.6 million residents** live within a 10-minute walk of a subway station but not of a step-free one.
- **570,000 residents** live over 20 minutes on foot from the subway and over 5 minutes from a frequent bus. More than half of them are in Queens.
- **16% of residents** can walk to a hospital in 10 minutes. By subway, bus or on foot, 56% reach one within 20.
- **Low-income areas are not generally farther away.** They are closer than high-income areas for 36 of the 42 place types. Colleges, museums, banks and ferries are among the exceptions.
- **St. George-New Brighton, Staten Island** reaches the citywide top 10 for need in 17 place types, across all six sectors.

`python src/findings.py` reproduces these.

**Crime, October 2025 to September 2026, against the year before:** 113,651 major crimes were reported, down 5%. Shootings fell 18% (624) and murders 24% (260). The Bronx has the highest rate, 19.3 per 1,000 residents.

## The seven views

| View | What it answers |
|---|---|
| **Access** | How long does it take to reach the nearest hospital, library, school...? On foot, or by subway and bus |
| **Need** | Where is a place both far away and most needed? |
| **What if** | If one more opened here, how many people would it help? Lists the best areas, or pick any spot |
| **Crime** | What is reported where, at what hour, and is it rising? 13 choices from murder to vandalism |
| **Area data** | 30 facts per area: population, income, health, crashes, felonies, housing complaints |
| **Neighborhood** | One neighborhood beside the city, or beside any other neighborhood |
| **Near me** | The closest place of all 42 kinds to any address, with minutes on foot, and crimes reported within ¼ mile |

Every map can switch between **Streets**, **Satellite** (city aerial photos from 2024) and **3D** buildings. Click a pin for its address and directions.

### What if: one more hospital on the Upper West Side

![A map of the Upper West Side shaded by minutes saved, beside a ranked list of the best areas. 59,563 residents would gain a 10-minute walk.](docs/images/what-if.webp)

### Need: far away and most needed

![A city map shaded by need score for hospitals, with Spring Creek-Starrett City ranked first at 78.](docs/images/need.webp)

### Near me: the closest of everything, here on satellite photos

![An aerial photo around an address in Kew Gardens, Queens, with a pin for the closest place of each kind and a list of walking minutes.](docs/images/near-me.webp)

<details>
<summary><b>More screenshots:</b> transit times, crime, two neighborhoods compared, area data, 3D</summary>

**Access by subway and bus**

![A city map shaded by transit time to the nearest hospital. 56% of residents arrive within 20 minutes.](docs/images/transit.webp)

**Crime**

![A city map shaded by major crimes reported, with a neighborhood ranking, totals by borough and a 5% fall from the year before.](docs/images/crime.webp)

**Neighborhood**

![Astoria and Riverdale side by side: walking minutes to every kind of place, area facts and two maps.](docs/images/neighborhood.webp)

**Area data**

![A city map shaded by population, with neighborhoods ranked from highest to lowest.](docs/images/area-data.webp)

**3D buildings**

![A tilted 3D street map around an address in Kew Gardens, Queens, with pins for the closest places.](docs/images/3d.webp)

</details>

### The 42 kinds of places

| Sector | Types |
|---|---|
| Healthcare | Hospitals, primary care clinics, community health centers, urgent care, dentists, optometrists, ophthalmologists, pharmacies, mental health clinics, nursing homes |
| Transportation | Subway, step-free subway, bus stops, frequent bus stops, commuter rail, ferry landings, bike share |
| Education | Child care, pre-K, elementary, middle and high schools (public, charter, private), special education, colleges, trade schools |
| Food | Supermarkets, small groceries, farmers markets, food pantries & kitchens, restaurants |
| Safety | Police stations, firehouses, ambulance stations |
| Community | Libraries, parks, playgrounds, community gardens, senior centers, community centers, museums, public restrooms, banks |

## Run it

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app/streamlit_app.py
```

The prepared data is included. To rebuild it from the sources:

```
.venv\Scripts\python -m pip install -r requirements-build.txt
.venv\Scripts\python src/fetch.py      # download the sources (several minutes; no keys needed)
.venv\Scripts\python src/build.py      # clean everything into data/processed
.venv\Scripts\python src/streets.py    # the walking network
.venv\Scripts\python src/travel.py     # walking and transit times
.venv\Scripts\python -m pytest -n 4
```

## How it works

**Walking time** follows real streets and paths: 21,000 miles of them from OpenStreetMap, without highways, at 3 miles an hour. Each tract is measured from five real addresses spread across it. Walks come out 25% to 40% longer than a straight line, and far longer across water: most of Roosevelt Island is about ¼ mile from a hospital in a straight line, and over 35 minutes on foot.

**Transit time** replays the real subway and bus timetables for a normal Wednesday. It starts every 15 minutes from 10am to noon and averages the trips, including the walk, the wait and up to several changes. Where walking is quicker, it uses walking.

**What if** adds one place and recalculates every walk. The best areas are those where the most residents would newly have a 10-minute walk.

Area figures are weighted by population. For most healthcare types, supermarkets, small groceries, bus, rail, colleges and banks, places up to 3 miles past the Nassau and Westchester line count toward travel time but not toward city totals.

**Pins** stand on the building where possible. Many sources only estimate a position along the block, so clinics, pharmacies, dentists, stores, restaurants and banks are matched to the city's 968,000 surveyed address points by house number, street and ZIP. Dentist and eye doctor offices typically moved about 80 feet. A pin that finds no exact match keeps its original position.

**The need score** is √(far × need), from 0 to 100. *Far* is how a tract's travel time ranks in the city. *Need* is the average rank of measures chosen for that place type, such as uninsured adults, poor health and poverty for clinics (`NEED` in `src/config.py`). Multiplying means a clinic next door cannot be a high priority, however great the need.

**Steady** shows how often a neighborhood stays in the citywide top 10 when the score is recalculated with other weights, or with one need measure removed.

**Frequent bus** means at least 6 buses an hour on average, all routes at the stop combined, 7am to 7pm on a typical Wednesday.

**Crime** covers the latest 12 full months, joined from two NYPD files. "Major crimes" are the NYPD's seven major felonies without rape. Rates use residents, not visitors.

**Checks:** 311 automated tests cover every view and filter. Walking times match a second, separate calculation, and five well-known subway and ferry trips come out at a sensible length. City median income from the build ($80,890) is within 1% of the Census figure ($80,483), and median rent matches it ($1,821).

## Sources

Links, licenses and required notices are in [CREDITS.md](CREDITS.md).

| Topic | Source |
|---|---|
| Population, income, housing | US Census ACS 2020–2024 |
| Health measures | CDC PLACES 2025 |
| Health facilities | NYS Department of Health, HRSA, national provider registry |
| Transit | MTA timetables, NYC Ferry, bike share stations |
| Streets and paths | OpenStreetMap contributors (ODbL), extract by BBBike |
| Schools and city facilities | NYC Facilities Database, US Department of Education (IPEDS 2024) |
| Food | USDA SNAP retailers, NYC Health |
| Crime | NYPD complaints and shootings |
| Parks, restrooms, 311, crashes, evictions | NYC Open Data |
| Banks | FDIC |
| Address lookup | US Census geocoder, NYC GeoSearch, NYC Address Points |
| Map backgrounds | OpenFreeMap (OpenStreetMap data), NYC 2024 aerial photos, USGS imagery |
| Icons | Maki (CC0), plus a few drawn for this project |

## Known limits

- **Walking times assume an average adult.** They leave out hills, waiting to cross, and whether a route is step-free or pleasant.
- **Transit covers subway, bus and the Staten Island Ferry,** not commuter rail, NYC Ferry or delays. The Staten Island Ferry is set to every 30 minutes rather than read from a timetable.
- **"What if" assumes everyone uses the nearest place.** It ignores cost, land and demand.
- **The score is relative.** Almost everyone lives near a dentist, so a "far" area may only be a few minutes away. Read the minutes beside the score.
- **The need measures and equal weights are judgment calls.** "Steady" tests them; it does not prove them.
- **CDC health figures are modeled estimates,** not counts of patients, and the model itself uses factors such as poverty.
- **Dentists, eye doctors, urgent care and trade schools are approximate.** Some may have moved or closed.
- **Missing places:** VA hospitals, state and federal parks, stores that do not accept SNAP, pharmacies outside New York Medicaid, and college branch campuses.
- **Crime data shows reports, not convictions,** and many crimes are never reported. The police shift each point to the nearest corner or mid-block.
- **Rape and other sex crimes are not mapped or counted.** To protect victims the police place them at the station house, so a map would be wrong.
- **Crime rates look high in business districts,** where most people present do not live.
- **Nearby does not mean available.** A place may be full, closed or not taking new patients.
- **Not every pin is exact.** Between 48% and 93% of pins matched a surveyed address, depending on the source. The rest are usually on the right block.
- `data/processed/build_report.json` lists what was left out, with counts.
- In "Near me", the typed address is sent to the city's GeoSearch service.

## Terms and licenses

| | |
|---|---|
| Code | [MIT License](LICENSE) |
| Data | Each source keeps its own terms: [list by file](data/processed/LICENSE.md). Files made from OpenStreetMap are under the [ODbL](https://opendatacommons.org/licenses/odbl/1-0/) |
| Use of the app | [Terms](TERMS.md) and [privacy](PRIVACY.md) |
| Credits | [Sources, notices, map styles, font and icons](CREDITS.md) |

Maps in the screenshots: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [OpenMapTiles](https://www.openmaptiles.org/), OpenFreeMap. Photos: NYC OTI 2024, USGS.

To report an error or ask for a listing to be removed, [open an issue](https://github.com/DhruvShah-Dev/nyc-access-explorer/issues).
