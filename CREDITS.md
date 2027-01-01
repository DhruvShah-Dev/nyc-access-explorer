# Credits and licenses

Thank you to the agencies and volunteers who make this data public. Names are used only to say where data came from. All trademarks belong to their owners, and none of them sponsors, endorses or is affiliated with this project.

The data was cleaned, combined, moved to matching addresses and summarized for this project, so it is no longer the official version. Go to the source for that.

## Notices

- Map and walking data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
- Map design and tiles: [OpenFreeMap](https://openfreemap.org), © [OpenMapTiles](https://www.openmaptiles.org/).
- This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.
- Transit schedules came from MTA servers and are stored with this app. They are not live, and the MTA does not license this app or vouch for it.

## Data

| Source | Used for | Terms |
|---|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright), extract by [BBBike](https://download.bbbike.org/osm/) | Streets and paths, walking times | ODbL 1.0: credit, and share changed data alike |
| [NYC Open Data](https://opendata.cityofnewyork.us/): City Planning, NYPD, Parks, Health, 311, DOT, city marshals and others | Facilities, schools, crime, parks, restaurants, complaints, crashes, evictions, addresses, boundaries | [Open use](https://opendata.cityofnewyork.us/faq/), no warranty |
| [NYC GeoSearch](https://geosearch.planninglabs.nyc/) | Address lookup | City service |
| [New York State open data](https://data.ny.gov/): Department of Health, Medicaid | Hospitals, clinics, nursing homes, pharmacies | [Lawful use](https://data.ny.gov/download/77gx-ii52/application/pdf), no warranty |
| [MTA](https://www.mta.info/developers) | Subway, bus and rail stations and schedules | [MTA data feed terms](https://www.mta.info/developers/terms-and-conditions) |
| [NYC Ferry](https://www.ferry.nyc/developer-tools/) | Ferry landings | Developer Terms on that page |
| [Citi Bike](https://citibikenyc.com/system-data), operated by Lyft Bikes and Scooters, LLC | Bike share stations | [Data license](https://citibikenyc.com/data-sharing-policy): not to be republished as a stand-alone dataset |
| [US Census Bureau](https://www.census.gov/programs-surveys/acs) | Population, income, housing (ACS 2020–2024), address lookup | US government data |
| [CDC PLACES 2025](https://www.cdc.gov/places/) | Health estimates | US government data |
| [HRSA](https://data.hrsa.gov/) | Community health centers | US government data |
| [CMS provider registry](https://npiregistry.cms.hhs.gov/) | Dentists, eye doctors, urgent care | US government data |
| [USDA SNAP retailers](https://www.fns.usda.gov/snap/retailer-locator) | Supermarkets, groceries | US government data |
| [US Department of Education, IPEDS](https://nces.ed.gov/ipeds/) | Colleges | US government data |
| [FDIC](https://api.fdic.gov/banks/docs/) | Banks | US government data |

## Map photos

NYC Office of Technology and Innovation (2024 aerial photos) and the US Geological Survey.

## Design and software

- Map styles adapted from [OpenFreeMap Liberty](https://github.com/hyperknot/openfreemap-styles), a fork of [OSM Liberty](https://github.com/maputnik/osm-liberty), based on [Mapbox Open Styles](https://github.com/mapbox/mapbox-gl-styles) © 2014 Mapbox. Colors and layers were changed. Code BSD 3-Clause, design CC BY. Full text: `app/assets/maps/LICENSE.md`.
- Typeface: [Archivo](https://github.com/Omnibus-Type/Archivo), SIL Open Font License 1.1. Full text: `app/static/OFL.txt`.
- Place icons: [Maki](https://github.com/mapbox/maki) (CC0), plus a few drawn for this project.
- Built with Streamlit, pydeck, GeoPandas, pandas, SciPy, PyArrow, Altair and Requests, each under its own open source license.

## Reusing this project

The code is under the MIT License (`LICENSE`). It does not cover the data, map styles, font or provider names. `data/processed/LICENSE.md` lists the terms for each data file.
