# Licenses for the data in this folder

The MIT License for the code does not cover these files. All are provided "as is", without warranty, and are changed from the originals. Sources and links are in [CREDITS.md](../../CREDITS.md).

## Open Database License

`streets.npz`, `between.npz`, `homes.parquet` and `travel.parquet` are made from OpenStreetMap data.

Contains information from [OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap contributors, which is made available here under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). If you share a changed version of these files, credit OpenStreetMap and keep it under the same license. `src/streets.py` and `src/travel.py` show how they were made.

## Other files

| File | Terms |
|---|---|
| `places.parquet` | A mix of sources, named in its `source` column. Each keeps its provider's terms. Rows marked "Public bike share feed" are from Lyft Bikes and Scooters, LLC and [may not be republished as a stand-alone dataset](https://citibikenyc.com/data-sharing-policy) |
| `crime.parquet`, `park_edges.parquet`, `boroughs.parquet`, `neighborhoods.parquet` | [NYC Open Data](https://opendata.cityofnewyork.us/faq/) |
| `tracts.parquet` | US Census Bureau, CDC and NYC Open Data |
| `build_report.json` | MIT, like the code |

Please do not use `crime.parquet` to try to identify anyone.
