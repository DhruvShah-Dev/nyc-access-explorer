"""Download every raw source into data/raw. Usage: python src/fetch.py [name ...]"""
import csv
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests

from config import ACS_TABLES, CDC, COUNTIES, CRIMES, NEARBY, NPI, RAW

YEAR_AGO = date.today() - timedelta(365)
NYC = "https://data.cityofnewyork.us/resource/"
MTA = "https://rrgtfsfeeds.s3.amazonaws.com/"
COUNTY_SQL = "(" + ",".join(f"'{c}'" for c in COUNTIES) + ")"
WIDE_SQL = "(" + ",".join(f"'{c}'" for c in COUNTIES + NEARBY) + ")"
# ZIP codes touching the city line in Nassau and Westchester
EDGE_ZIPS = ["11001", "11003", "11010", "11020", "11021", "11023", "11024", "11030", "11040", "11042", "11096", "11509",
             "11516", "11552", "11557", "11559", "11580", "11581", "11598", "10550", "10552", "10553", "10701", "10704",
             "10705", "10708", "10803"]

FILES = {
    "tracts.geojson": (NYC + "63ge-mke6.geojson", {"$limit": 5000}),
    "facilities.json": (NYC + "ji82-xba5.json", {
        "$select": "uid,facname,address,boro,zipcode,latitude,longitude,facgroup,facsubgrp,factype,datasource",
        "$where": "facgroup in('SCHOOLS (K-12)','VOCATIONAL AND PROPRIETARY SCHOOLS')"
                  " or facsubgrp='DOE UNIVERSAL PRE-KINDERGARTEN' or factype='OUTPATIENT MENTAL HEALTH'"
                  " or facsubgrp in('DAY CARE','SOUP KITCHENS AND FOOD PANTRIES','PUBLIC LIBRARIES','MUSEUMS')"
                  " or factype in('SENIOR CENTER','POLICE STATION','FIREHOUSE','EMERGENCY MEDICAL STATION','AMBULANCE STATION')"
                  " or factype like 'NYCHA COMMUNITY CENTER%'"
                  " or facname in('WHITEHALL TERMINAL','ST. GEORGE FERRY TERMINAL')",
        "$limit": 50000}),
    "zips.json": (NYC + "ji82-xba5.json", {"$select": "distinct zipcode", "$limit": 1000}),
    "places_cdc.json": ("https://data.cdc.gov/resource/cwsq-ngmh.json", {
        "$select": "locationname,measureid,data_value",
        "$where": f"stateabbr='NY' and countyname in{COUNTY_SQL} and datavaluetypeid='CrdPrv' and measureid in"
                  "(" + ",".join(f"'{m}'" for m in CDC) + ")",
        "$limit": 100000}),
    "health_facilities.json": ("https://health.data.ny.gov/resource/vn5v-hh5r.json", {
        "$select": "fac_id,facility_name,description,address1,city,fac_zip,county,latitude,longitude",
        "$where": f"county in{WIDE_SQL}", "$limit": 5000}),
    "health_services.json": ("https://health.data.ny.gov/resource/2g9y-7kqm.json", {
        "$select": "distinct fac_id,attribute_value",
        "$where": "attribute_value in('Medical Services - Primary Care','Primary Medical Care O/P')",
        "$limit": 50000}),
    "hrsa.csv": ("https://data.hrsa.gov/DataDownload/DD_Files/Health_Center_Service_Delivery_and_LookAlike_Sites.csv", {}),
    "pharmacies.json": ("https://health.data.ny.gov/resource/keti-qx5t.json", {
        "$select": "npi,mmis_name,medicaid_type,service_address,city,zip_code,county,latitude,longitude,updated",
        "$where": "profession_or_service='PHARMACY' and upper(county) in" + WIDE_SQL.upper(),
        "$limit": 20000}),
    "colleges.zip": ("https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip", {}),
    "snap.json": ("https://services1.arcgis.com/RLQu0rK7h4kbsBq5/arcgis/rest/services/snap_retailer_location_data/"
                  "FeatureServer/0/query", {
        "where": "State='NY' AND County IN " + WIDE_SQL.upper(), "outFields": "*", "returnGeometry": "false", "f": "json"}),
    "farmers.json": (NYC + "8vwk-6iz2.json", {"$where": "year >= '2025'", "$limit": 5000}),
    "restaurants.json": (NYC + "43nn-pn8j.json", {
        "$select": "camis,dba,building,street,zipcode,cuisine_description,latitude,longitude,max(inspection_date) as last",
        "$group": "camis,dba,building,street,zipcode,cuisine_description,latitude,longitude", "$limit": 60000}),
    "restrooms.json": (NYC + "i7jb-7jku.json", {"$limit": 5000}),
    "playgrounds.geojson": (NYC + "j55h-3upk.geojson", {"$limit": 5000}),
    "parks.geojson": (NYC + "enfh-gkve.geojson", {"$limit": 5000}),
    "banks.json": ("https://api.fdic.gov/banks/locations", {
        "filters": 'STALP:NY AND COUNTY:("Bronx","Kings","New York","Queens","Richmond","Nassau","Westchester")',
        "fields": "NAME,OFFNAME,ADDRESS,ZIP,LATITUDE,LONGITUDE,SERVTYPE_DESC", "limit": 10000}),
    "crashes.json": (NYC + "h9gi-nx95.json", {
        "$select": "latitude,longitude,number_of_persons_injured as injured,number_of_persons_killed as killed,crash_date",
        "$where": f"crash_date >= '{YEAR_AGO}' and (number_of_persons_injured > 0 or number_of_persons_killed > 0)",
        "$limit": 200000}),
    "evictions.json": (NYC + "6z8x-wfk4.json", {
        "$select": "latitude,longitude,executed_date",
        "$where": f"executed_date >= '{YEAR_AGO}' and residential_commercial_ind='Residential'", "$limit": 100000}),
    **{f"311_{k}.json": (NYC + "erm2-nwe9.json", {
        "$select": "latitude,longitude,count(*) as n", "$group": "latitude,longitude",
        "$where": f"created_date >= '{YEAR_AGO}' and latitude is not null and {w}", "$limit": 500000})
       for k, w in {"heat": "complaint_type='HEAT/HOT WATER'", "rodent": "complaint_type='Rodent'",
                    "noise": "complaint_type like 'Noise%'"}.items()},
    "streets.osm.pbf": ("https://download.bbbike.org/osm/bbbike/NewYork/NewYork.osm.pbf", {}),
    "subway.json": ("https://data.ny.gov/resource/39hk-dx4f.json", {"$limit": 2000}),
    "citibike.json": ("https://gbfs.citibikenyc.com/gbfs/en/station_information.json", {}),
    "nycferry.zip": ("http://nycferry.connexionz.net/rtt/public/resource/gtfs.zip", {}),
    **{f"{f}.zip": (f"{MTA}{f}.zip", {}) for f in
       ("gtfs_subway", "gtfs_b", "gtfs_bx", "gtfs_m", "gtfs_q", "gtfs_si", "gtfs_busco", "gtfslirr", "gtfsmnr")},
}


def get(url, params=None, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=90)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def fetch_file(name):
    url, params = FILES[name]
    body = get(url, params).content
    (RAW / name).write_bytes(body)
    return name, len(body)


def fetch_snap():
    """The USDA map service returns 2,000 rows a page."""
    url, params = FILES["snap.json"]
    rows = []
    while True:
        d = get(url, {**params, "resultOffset": len(rows), "resultRecordCount": 2000, "orderByFields": "ObjectId"}).json()
        rows += [f["attributes"] for f in d["features"]]
        if not d.get("exceededTransferLimit"):
            break
    (RAW / "snap.json").write_text(json.dumps(rows))
    return "snap.json", len(rows)


def fetch_points():
    """Every surveyed address in the city, about a million, in pages."""
    ask = {"$select": "house_number,house_number_suffix,full_street_name,zipcode,the_geom", "$order": "objectid", "$limit": 200000}
    url = NYC + "uf93-f8nk"
    total = int(get(url + ".json", {"$select": "count(*) as n"}).json()[0]["n"])
    with ThreadPoolExecutor(5) as ex:
        pages = list(ex.map(lambda o: get(url + ".csv", {**ask, "$offset": o}).text, range(0, total, 200000)))
    lines = [pages[0].rstrip()] + [p.split("\n", 1)[1].rstrip() for p in pages[1:]]
    (RAW / "address_points.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "address_points.csv", total


def fetch_crime():
    """Two years of crime reports. The police keep this year and earlier years in separate files."""
    now, old = NYC + "5uac-w243", NYC + "qgea-i56i"
    end = get(now + ".json", {"$select": "max(rpt_dt) as d"}).json()[0]["d"][:10]
    names = sorted({n for _, v in CRIMES.values() for n in v})
    ask = {"$select": "cmplnt_num,rpt_dt,cmplnt_fr_tm,law_cat_cd,ofns_desc,prem_typ_desc,boro_nm,latitude,longitude", "$limit": 100000}
    want = "law_cat_cd in('FELONY','MISDEMEANOR') and (law_cat_cd='FELONY' or ofns_desc in(" + ",".join(f"'{n}'" for n in names) + "))"
    y, m = int(end[:4]), int(end[5:7])
    firsts = [date(y + (m - i - 1) // 12, (m - i - 1) % 12 + 1, 1) for i in range(-1, 24)][::-1]  # 24 months and the day after
    start = str(firsts[0])
    jobs = [(now if a.year == y else old, f"rpt_dt >= '{a}' and rpt_dt < '{b}' and {want}") for a, b in zip(firsts, firsts[1:])]
    with ThreadPoolExecutor(4) as ex:  # one month at a time: quick, and no sorting needed
        pages = list(ex.map(lambda j: get(j[0] + ".csv", {**ask, "$where": j[1]}).text, jobs))
    lines = [pages[0].rstrip()] + [p.split("\n", 1)[1].rstrip() for p in pages[1:]]
    body = "\n".join(lines) + "\n"
    (RAW / "crime.csv").write_text(body, encoding="utf-8")
    shots = get(NYC + "5ucz-vwe8.csv", {"$where": f"occur_date >= '{start}'", "$limit": 50000}).content
    (RAW / "shootings.csv").write_bytes(shots)
    return "crime.csv", body.count("\n") - 1


def fetch_acs(table):
    """Census 5-year file for the whole US, sorted by area: find the NYC tracts by bisection, download only those."""
    url = ("https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/"
           f"acsdt5y2024-{table.lower()}.dat")
    s = requests.Session()
    size = int(s.head(url, timeout=60).headers["Content-Length"])

    def part(a, b):
        for i in range(4):
            try:
                r = s.get(url, headers={"Range": f"bytes={a}-{b}"}, timeout=60)
                if r.status_code == 206:
                    return r.content
            except requests.RequestException:
                pass
            time.sleep(2 ** i)
        raise RuntimeError(f"{table}: range request failed")

    def first_line_from(key):
        lo, hi = 0, size
        while hi - lo > 60_000:
            mid = (lo + hi) // 2
            line = part(mid, min(mid + 6000, size - 1)).split(b"\n", 1)[1]
            if line.split(b"|", 1)[0] < key:
                lo = mid
            else:
                hi = mid
        return lo, hi

    head = part(0, 8000).split(b"\n", 1)[0]
    a, _ = first_line_from(b"1400000US36005")
    _, b = first_line_from(b"1400000US36086")
    want = tuple(f"1400000US{c}".encode() for c in ("36005", "36047", "36061", "36081", "36085"))
    rows = [x for x in part(a, min(b + 6000, size - 1)).split(b"\n") if x.startswith(want)]
    if len(rows) != 2327:
        raise RuntimeError(f"{table}: expected 2,327 NYC tracts, got {len(rows)}")
    (RAW / f"acs_{table}.dat").write_bytes(b"\n".join([head, *rows]))
    return f"acs_{table}.dat", len(rows)


def npi_zip(job):
    """All registry entries for one ZIP and search term. The API stops at 1,200 per query."""
    zip_code, term = job
    rows = []
    for skip in range(0, 1200, 200):
        res = get("https://npiregistry.cms.hhs.gov/api/", dict(
            version="2.1", postal_code=zip_code + "*", taxonomy_description=term,
            address_purpose="LOCATION", limit=200, skip=skip)).json()
        if "results" not in res:
            raise RuntimeError(f"{job}: {res}")
        rows += res["results"]
        if len(res["results"]) < 200:
            return rows, False
    return rows, True


def fetch_npi(only=None):
    """`only`: fetch just these ZIP codes and add them to the existing file."""
    zips = only or sorted({r["zipcode"][:5] for r in json.loads((RAW / "zips.json").read_text())
                   if r.get("zipcode", "")[:3] in {"100", "101", "102", "103", "104", "110", "111", "112", "113", "114", "116"}} | set(EDGE_ZIPS))
    jobs = [(z, t) for t in NPI for z in zips]
    seen, capped = {}, []
    if only:
        with open(RAW / "npi.csv", encoding="utf-8") as f:
            seen = {(r["npi"], r["type"]): r for r in csv.DictReader(f)}
    with ThreadPoolExecutor(8) as ex:
        for (z, term), (rows, cap) in zip(jobs, ex.map(npi_zip, jobs)):
            if cap:
                capped.append((z, term))
            kind, codes = NPI[term]
            for r in rows:
                tax = [t for t in r["taxonomies"] if t["primary"] and t["code"].startswith(codes)]
                loc = [a for a in r["addresses"] if a["address_purpose"] == "LOCATION"]
                if not tax or not loc or loc[0]["postal_code"][:5] != z:
                    continue
                a, org = loc[0], r["enumeration_type"] == "NPI-2"
                # People are kept as a count only; just businesses keep a name.
                names = [o["organization_name"] for o in r["other_names"] if o.get("type") == "Doing Business As"]
                seen[(r["number"], kind)] = dict(
                    npi=r["number"], type=kind, is_org=int(org),
                    name=(names[0] if names else r["basic"].get("organization_name", "")) if org else "",
                    address=a["address_1"], city=a["city"], zip=z, updated=r["basic"].get("last_updated", ""))
    if capped:
        print("WARNING capped at 1,200:", capped)
    with open(RAW / "npi.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["npi", "type", "is_org", "name", "address", "city", "zip", "updated"])
        w.writeheader()
        w.writerows(seen.values())
    return "npi.csv", len(seen)


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    acs = {f"acs_{t}.dat": t for t in ACS_TABLES}
    want = sys.argv[1:] or [*FILES, *acs, "npi.csv", "address_points.csv", "crime.csv"]
    log_path = RAW / "manifest.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else {}
    with ThreadPoolExecutor(8) as ex:
        jobs = [ex.submit(fetch_file, w) for w in want if w in FILES and w != "snap.json"]
        jobs += [ex.submit(fetch_acs, acs[w]) for w in want if w in acs]
        jobs += [ex.submit(fetch_snap)] if "snap.json" in want else []
        jobs += [ex.submit(fetch_points)] if "address_points.csv" in want else []
        jobs += [ex.submit(fetch_crime)] if "crime.csv" in want else []
        done = [j.result() for j in jobs]
    if "npi.csv" in want:
        done.append(fetch_npi())
    for name, size in done:
        log[name] = {"downloaded": str(date.today()), "size": size}
        print(f"{name:28}{size:>12,}")
    for f in RAW.iterdir():  # also list files fetched in an earlier run
        if f.name != "manifest.json" and f.name not in log:
            log[f.name] = {"downloaded": str(date.fromtimestamp(f.stat().st_mtime)), "size": f.stat().st_size}
    log_path.write_text(json.dumps(log, indent=1))
