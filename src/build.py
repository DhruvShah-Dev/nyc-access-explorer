"""Build the two clean tables the app reads: places.parquet and tracts.parquet (+ outlines)."""
import json
import re
from datetime import date, timedelta

import geopandas as gpd
import pandas as pd

import geocode
import gtfs
import people
import pinpoint
from config import BOROUGHS, CRS_FT, FREQUENT_BUSES_PER_HOUR, FT_PER_MILE, NEARBY_MILES, OUT, OUTSIDE, RAW, TYPE_SECTOR

# The city's tract shapes put these piers in Manhattan, across the river.
PIER_BOROUGH = {"Greenpoint": "Brooklyn", "Astoria": "Queens", "Long Island City": "Queens"}

STAFF_ONLY = ["Highbridge Yard", "Hillside Facility"]  # trains stop here for railroad workers only

MOVED = {}  # how far each source's points moved to reach their building
REPORT = {}  # what was dropped and why; saved to data/processed/build_report.json


def table(name):
    return pd.DataFrame(json.loads((RAW / name).read_text(encoding="utf-8")))


def rows(df, kind, name, lat, lon, detail="", address="", source=""):
    pick = lambda v: df[v] if isinstance(v, str) and v in df else v
    return pd.DataFrame({"type": kind, "name": pick(name), "detail": pick(detail), "address": pick(address),
                         "lat": pd.to_numeric(pick(lat), errors="coerce"),
                         "lon": pd.to_numeric(pick(lon), errors="coerce"), "source": source}, index=df.index)


def on_building(df, lat, lon, address, zip_code, source):
    """Same table with its points moved onto the building, where the address matches exactly."""
    a, b, feet = pinpoint.snap(df[lat], df[lon], df[address], df[zip_code])
    # A misspelled address follows the correct spelling found at the same starting point, so one building stays one pin.
    spot = [pd.to_numeric(df[c], errors="coerce").round(5) for c in (lat, lon)]
    hit = feet.notna()
    a, b, feet = (v.where(hit, v.where(hit).groupby(spot).transform("first").fillna(v)) for v in (a, b, feet))
    MOVED[source] = (feet, len(df))
    return df.assign(**{lat: a, lon: b})


# ---------- areas ----------
def build_tracts():
    """City tracts with a point inside each, and every measure from people.py."""
    t = gpd.read_file(RAW / "tracts.geojson").to_crs(CRS_FT)
    t = t.rename(columns={"boroname": "borough", "ntaname": "neighborhood"})[["geoid", "borough", "neighborhood", "geometry"]]
    t = people.add_measures(t)
    pt = t.representative_point()
    t["x"], t["y"] = pt.x, pt.y
    return t


# ---------- healthcare ----------
def healthcare():
    h = table("health_facilities.json")
    primary = set(table("health_services.json").fac_id.astype(str))
    src = "NYS Dept of Health"
    blank = h.latitude.isna()
    fix = h[blank].assign(address_clean=h.address1.map(geocode.clean_address), zip=h.fac_zip.str[:5])
    fix = fix.merge(geocode.geocode(fix[["address_clean", "zip"]]), on=["address_clean", "zip"], how="left").set_index(fix.index)
    h.loc[blank, "latitude"], h.loc[blank, "longitude"] = fix.lat, fix.lon
    h = on_building(h, "latitude", "longitude", "address1", "fac_zip", src)
    REPORT["state facilities without coordinates"] = f"{int(blank.sum())}, of which {int(fix.lat.notna().sum())} located by address"
    clinic = h.description.isin(["Diagnostic and Treatment Center", "Diagnostic and Treatment Center Extension Clinic",
                                 "Hospital Extension Clinic"])
    REPORT["state clinics left out: no primary care service"] = int((clinic & ~h.fac_id.astype(str).isin(primary)).sum())
    yield rows(h[h.description == "Hospital"], "Hospitals", "facility_name", "latitude", "longitude", "", "address1", src)
    yield rows(h[clinic & h.fac_id.astype(str).isin(primary)], "Primary care clinics", "facility_name", "latitude",
               "longitude", "description", "address1", src)
    yield rows(h[h.description == "Residential Health Care Facility - SNF"], "Nursing homes", "facility_name",
               "latitude", "longitude", "", "address1", src)

    c = pd.read_csv(RAW / "hrsa.csv", dtype=str, encoding="utf-8-sig", index_col=False)
    c = c[(c["Site State Abbreviation"] == "NY") & (c["Site Status Description"] == "Active")]
    fixed = (c["Health Center Location Type Description"] == "Permanent") & \
        ~c["Health Center Service Delivery Site Location Setting Description"].fillna("").str.contains("School")
    c = on_building(c, "Geocoding Artifact Address Primary Y Coordinate", "Geocoding Artifact Address Primary X Coordinate",
                    "Site Address", "Site Postal Code", "HRSA")
    yield rows(c[fixed], "Community health centers", "Site Name", "Geocoding Artifact Address Primary Y Coordinate",
               "Geocoding Artifact Address Primary X Coordinate", "", "Site Address", "HRSA")

    m = table("facilities.json")
    m = m[m.factype == "OUTPATIENT MENTAL HEALTH"]
    yield rows(m, "Mental health clinics", "facname", "latitude", "longitude", "", "address", "NYC Facilities Database")

    p = on_building(table("pharmacies.json"), "latitude", "longitude", "service_address", "zip_code", "NYS Medicaid providers")
    yield rows(p, "Pharmacies", "mmis_name", "latitude", "longitude", "", "service_address", "NYS Medicaid providers")

    # Registry lists people and businesses; the map needs offices, so group by address.
    n = pd.read_csv(RAW / "npi.csv", dtype=str, keep_default_na=False)
    home = n.address.str.upper().str.contains(geocode.HOME)
    REPORT["registry entries left out: apartment address"] = int(home.sum())
    n = n[~home].assign(address_clean=lambda d: d.address.map(geocode.clean_address))
    n = n.merge(geocode.geocode(n[["address_clean", "zip"]]), on=["address_clean", "zip"], how="left")
    n = on_building(n, "lat", "lon", "address", "zip", "National provider registry")
    REPORT["registry addresses not located"] = int(n[n.lat.isna()][["address_clean", "zip"]].drop_duplicates().shape[0])
    n = n[n.lat.notna()]
    for kind, g in n.groupby("type"):
        # Two spellings of one address land on the same coordinates.
        o = g.groupby([g.lat.round(5), g.lon.round(5)]).agg(
            address=("address_clean", "first"), people=("is_org", lambda s: int((s == "0").sum())),
            name=("name", lambda s: next((x for x in s if x), ""))).reset_index()
        label = {"Dentists": "Dental office", "Optometrists": "Optometry office",
                 "Ophthalmologists": "Eye doctor office", "Urgent care": "Urgent care"}[kind]
        o["name"] = o.name.where(o.name != "", label)
        noun = {"Urgent care": "provider"}.get(kind, kind[:-1].lower())
        o["detail"] = [f"{k} {noun}{'s' if k > 1 else ''} listed" if k else "" for k in o.people]
        yield rows(o, kind, "name", "lat", "lon", "detail", "address", "National provider registry")


# ---------- transportation ----------
def transportation():
    s = table("subway.json")
    s["access"] = s.ada.map({"0": "Not step-free", "1": "Step-free", "2": "Step-free in one direction"})
    s["info"] = s.daytime_routes + " · " + s.access
    yield rows(s, "Subway stations", "stop_name", "gtfs_latitude", "gtfs_longitude", "info", "", "MTA")
    yield rows(s[s.ada == "1"], "Step-free subway stations", "stop_name", "gtfs_latitude", "gtfs_longitude",
               "info", "", "MTA")

    day, _ = gtfs.typical_wednesday(date.today() + timedelta(5))
    REPORT["bus frequency measured on"] = str(day)
    b = gtfs.bus_stops(day)
    b["info"] = b.routes + " · " + b.per_hour.map("{:g}".format) + " buses an hour"
    yield rows(b, "Bus stops", "stop_name", "stop_lat", "stop_lon", "info", "", "MTA schedules")
    yield rows(b[b.per_hour >= FREQUENT_BUSES_PER_HOUR], "Frequent bus stops", "stop_name", "stop_lat", "stop_lon",
               "info", "", "MTA schedules")

    for feed, line in (("gtfslirr", "LIRR"), ("gtfsmnr", "Metro-North")):
        st = gtfs.stations(feed, day)
        yield rows(st[~st.stop_name.isin(STAFF_ONLY)].assign(line=line), "Commuter rail", "stop_name", "stop_lat", "stop_lon", "line", "", "MTA schedules")

    f = gtfs.stations("nycferry", day)
    yield rows(f.assign(line="NYC Ferry"), "Ferry landings", "stop_name", "stop_lat", "stop_lon", "line", "", "NYC Ferry")
    si = table("facilities.json")
    si = si[si.facname.isin(["WHITEHALL TERMINAL", "ST. GEORGE FERRY TERMINAL"])].drop_duplicates("facname")
    yield rows(si.assign(line="Staten Island Ferry"), "Ferry landings", "facname", "latitude", "longitude", "line",
               "address", "NYC Facilities Database")

    k = pd.DataFrame(json.loads((RAW / "citibike.json").read_text(encoding="utf-8"))["data"]["stations"])
    k["info"] = k.capacity.astype(str) + " docks"
    yield rows(k[k.capacity > 0], "Bike share", "name", "lat", "lon", "info", "", "Public bike share feed")


# ---------- education ----------
E, M, H = "Elementary schools", "Middle schools", "High schools"


def school_levels(factype, name):
    """A school can serve several levels, e.g. K-8 is both elementary and middle."""
    if "SPECIAL EDUCATION" in factype or "SWD" in factype or "DISABILITIES" in factype:
        return ["Special education"]
    if factype.startswith("CHARTER SCHOOL"):  # state list of extra campuses has no level: read it from the name
        out = [lvl for lvl, pat in ((E, r"ELEMENTARY|\bES\b|LOWER"), (M, r"MIDDLE|\bC?MS\b"), (H, r"HIGH SCHOOL|\bHS\b"))
               if re.search(pat, name)]
        return out
    for start, out in (("ELEMENTARY", [E]), ("K-8", [E, M]), ("JUNIOR HIGH", [M]), ("MIDDLE", [M]),
                       ("SECONDARY", [M, H]), ("HIGH", [H]), ("K-12", [E, M, H])):
        if factype.startswith(start):
            return out
    return []


def education():
    f = table("facilities.json")
    src = "NYC Facilities Database"
    care = f[(f.facsubgrp == "DAY CARE") & f.factype.isin(["DAY CARE", "SCHOOL BASED CHILD CARE - PRESCHOOL"])]
    yield rows(care, "Child care", "facname", "latitude", "longitude", "", "address", src)
    pre = f[f.facsubgrp == "DOE UNIVERSAL PRE-KINDERGARTEN"]
    yield rows(pre, "Pre-K", "facname", "latitude", "longitude", "", "address", src)

    k = f[(f.facgroup == "SCHOOLS (K-12)") & ~f.facsubgrp.str.startswith("GED") &
          ~f.factype.str.contains("NYCHA|FOREIGN")].copy()
    k["run_by"] = k.facsubgrp.map(lambda s: "Charter" if "CHARTER" in s else "Private" if "NON-PUBLIC" in s else "Public")
    k.loc[k.factype.str.contains("- CHARTER"), "run_by"] = "Charter"
    k.loc[k.factype.str.contains("PRIVATE SCHOOLS FOR SWD"), "run_by"] = "Private"
    k["type"] = [school_levels(a, b.upper()) for a, b in zip(k.factype, k.facname)]
    REPORT["schools left out: level not stated"] = int((k.type.str.len() == 0).sum())
    k = k.explode("type").dropna(subset="type")
    for kind, g in k.groupby("type"):
        yield rows(g, kind, "facname", "latitude", "longitude", "run_by", "address", src)

    c = pd.read_csv(RAW / "colleges.zip", dtype=str, encoding="utf-8-sig", encoding_errors="replace")
    c.columns = c.columns.str.strip()
    c = c[c.COUNTYCD.isin(["36005", "36047", "36061", "36081", "36085", "36059", "36119"]) & (c.CYACTIVE == "1") & (c.DEGGRANT == "1") &
          c.ICLEVEL.isin(["1", "2"]) & (c.INSTNM != "CUNY System Office")]
    c = c.assign(run_by=c.CONTROL.eq("1").map({True: "Public", False: "Private"}) + " · " +
                 c.ICLEVEL.map({"1": "4-year", "2": "2-year"}))
    yield rows(c, "Colleges & universities", "INSTNM", "LATITUDE", "LONGITUD", "run_by", "ADDR", "US Dept of Education")
    v = f[f.factype.isin(["LICENSED PRIVATE SCHOOLS", "REGISTERED BUSINESS SCHOOLS"])]
    yield rows(v, "Trade & business schools", "facname", "latitude", "longitude", "", "address", src)


# ---------- food, safety, community ----------
def food():
    s = on_building(table("snap.json"), "Latitude", "Longitude", "Store_Street_Address", "Zip_Code", "USDA SNAP retailers")
    for kind, groups in (("Supermarkets", ["Supermarket", "Super Store"]),
                         ("Small groceries", ["Grocery Store", "Convenience Store"])):
        yield rows(s[s.Store_Type.isin(groups)], kind, "Store_Name", "Latitude", "Longitude", "",
                   "Store_Street_Address", "USDA SNAP retailers")
    m = table("farmers.json")
    m = m[m.year == m.year.max()]
    m = m.assign(when=m.daysoperation.fillna("") + " · " + m.hoursoperations.fillna(""))
    yield rows(m, "Farmers markets", "marketname", "latitude", "longitude", "when", "streetaddress", "NYC Health")
    f = table("facilities.json")
    p = f[f.factype.isin(["FOOD PANTRY", "SOUP KITCHEN"])]
    yield rows(p, "Food pantries & kitchens", "facname", "latitude", "longitude", "factype", "address",
               "NYC Facilities Database")
    r = table("restaurants.json")
    REPORT["restaurants left out: never inspected"] = int((r["last"] < "2000").sum())
    r = r[r["last"] >= "2000"].drop_duplicates("camis")
    r = r.assign(addr=r.building.fillna("") + " " + r.street.fillna(""))
    r = on_building(r, "latitude", "longitude", "addr", "zipcode", "NYC Health restaurants")
    yield rows(r, "Restaurants", "dba", "latitude", "longitude", "cuisine_description", "addr", "NYC Health")


def safety():
    f, src = table("facilities.json"), "NYC Facilities Database"
    for kind, types in (("Police stations", ["POLICE STATION"]), ("Firehouses", ["FIREHOUSE"]),
                        ("Ambulance stations", ["AMBULANCE STATION", "EMERGENCY MEDICAL STATION"])):
        yield rows(f[f.factype.isin(types)], kind, "facname", "latitude", "longitude", "", "address", src)


PARKS = ["Neighborhood Park", "Community Park", "Flagship Park", "Nature Area", "Recreational Field/Courts",
         "Waterfront Facility", "Historic House Park"]


def park_shapes():
    g = gpd.read_file(RAW / "parks.geojson").to_crs(CRS_FT)
    return g[g.geometry.notna() & ~g.geometry.is_empty]


def park_edges():
    """Points every 200 ft around each park, so distance is to the park's edge and not its middle."""
    g = park_shapes()
    g = g[g.typecategory.isin(PARKS) & (g.acres.astype(float) >= .5)]
    line = g.geometry.boundary.segmentize(200)
    e = line.get_coordinates()
    return pd.DataFrame({"name": g.signname.loc[e.index].map(tidy).to_numpy(), "x": e.x.to_numpy(), "y": e.y.to_numpy()})


def community():
    f, src = table("facilities.json"), "NYC Facilities Database"
    nycha = f.factype.eq("NYCHA COMMUNITY CENTER") | f.factype.str.startswith("NYCHA COMMUNITY CENTER - COMMUNITY CENTER")
    for kind, mask in (("Libraries", f.factype == "PUBLIC LIBRARY"), ("Senior centers", f.factype == "SENIOR CENTER"),
                       ("Community centers", nycha), ("Museums", f.facsubgrp == "MUSEUMS")):
        yield rows(f[mask], kind, "facname", "latitude", "longitude", "", "address", src)

    def middle(g):
        p = g.geometry.representative_point().to_crs(4326)
        return g.assign(lat=p.y, lon=p.x)
    g = middle(park_shapes())
    g["size"] = g.acres.astype(float).map("{:,.1f} acres".format)
    yield rows(g[g.typecategory.isin(PARKS) & (g.acres.astype(float) >= .5)], "Parks", "signname", "lat", "lon", "size",
               "location", "NYC Parks")
    yield rows(g[g.typecategory == "Garden"], "Community gardens", "signname", "lat", "lon", "", "location", "NYC Parks")
    y = gpd.read_file(RAW / "playgrounds.geojson").to_crs(CRS_FT)
    y = middle(y[y.geometry.notna() & ~y.geometry.is_empty])
    yield rows(y, "Playgrounds", "publicname", "lat", "lon", "", "publiclocation", "NYC Parks")

    r = table("restrooms.json")
    REPORT["public restrooms left out: closed"] = int((r.status != "Operational").sum())
    yield rows(r[r.status == "Operational"], "Public restrooms", "facility_name", "latitude", "longitude",
               "hours_of_operation", "", "NYC Open Data")
    b = pd.DataFrame([x["data"] for x in json.loads((RAW / "banks.json").read_text(encoding="utf-8"))["data"]])
    b = b[b.SERVTYPE_DESC.str.upper().isin(["FULL SERVICE - BRICK AND MORTAR", "FULL SERVICE - RETAIL"])]
    b = on_building(b, "LATITUDE", "LONGITUDE", "ADDRESS", "ZIP", "FDIC")
    yield rows(b, "Banks", "NAME", "LATITUDE", "LONGITUDE", "OFFNAME", "ADDRESS", "FDIC")


# ---------- combine ----------
SMALL = {"Of", "The", "And", "For", "At", "In"}
KEEP = {"LLC", "NYU", "NYC", "CUNY", "SUNY", "CVS", "PS", "MS", "IS", "HS", "JHS", "II", "III", "IV", "VI", "NY", "VA", "KIPP",
        "BMCC", "YMCA", "YWCA", "LIRR", "STEM", "SUNY", "US", "PC", "DDS", "OD", "MD", "PLLC", "DMD", "NYPD", "FDNY", "EMS", "NYCHA", "NYS"}


def tidy(s):
    """ALL-CAPS source names -> readable names; names already in mixed case are left alone."""
    s = re.sub(r"\s+", " ", str(s)).strip()
    if s != s.upper():
        return s
    words = [w if w.strip(".,()-") in KEEP or re.match(r"^[A-Z]\.", w) else w.capitalize() for w in s.split(" ")]
    out = " ".join(w.lower() if i and w in SMALL else w for i, w in enumerate(words))
    out = re.sub(r"^(.*), the$", r"The \1", out, flags=re.I)
    return re.sub(r"([-(/&])([a-z])", lambda m: m[1] + m[2].upper(), out)


def build():
    tracts = build_tracts()
    p = pd.concat([*healthcare(), *transportation(), *education(), *food(), *safety(), *community()], ignore_index=True)
    p["name"] = p.name.map(tidy)
    p["address"] = p.address.fillna("").map(tidy)
    p["detail"] = p.detail.fillna("").map(tidy)
    p["sector"] = p.type.map(TYPE_SECTOR)
    counts = {"raw": p.groupby("type").size()}

    p = p[p.lat.between(40.4, 41.0) & p.lon.between(-74.4, -73.6)]
    g = gpd.GeoDataFrame(p, geometry=gpd.points_from_xy(p.lon, p.lat), crs=4326).to_crs(CRS_FT)
    # Piers and bridges sit just off the shoreline, so accept up to 1,000 ft from a tract.
    # Other points must fall inside one; those just past the city line are kept for distance only.
    j = gpd.sjoin_nearest(g, tracts[["geoid", "borough", "neighborhood", "geometry"]], max_distance=NEARBY_MILES * FT_PER_MILE, distance_col="off")
    j["want"] = j.name.map(PIER_BOROUGH).where(j["type"] == "Ferry landings")
    wrong = j[j.want.notna() & (j.want != j.borough)]
    for i, w in wrong.iterrows():
        near = tracts[tracts.borough == w.want]
        t = near.loc[near.distance(w.geometry).idxmin()]
        j.loc[i, ["borough", "neighborhood", "geoid"]] = [t.borough, t.neighborhood, t.geoid]
    j = j[~j.index.duplicated()]
    j["in_city"] = (j.off <= 60) | (j["type"].isin(["Ferry landings", "Parks"]) & (j.off <= 1500))
    j = j[j.in_city | (j.lon > -73.92)]  # Westchester and Nassau lie east of here; New Jersey is across the river
    j.loc[~j.in_city, ["borough", "neighborhood"]] = OUTSIDE
    j.loc[~j.in_city, "geoid"] = ""
    counts["in city"] = j[j.in_city].groupby("type").size()

    # Same type, same name, same spot (about 30 ft) is one place.
    j["key"] = j.name.str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
    j["gx"], j["gy"] = (j.geometry.x / 30).round(), (j.geometry.y / 30).round()
    keys = ["type", "key", "gx", "gy"]
    j = j[~j.duplicated(keys) | j.sector.eq("Transportation")]
    counts["final"] = j[j.in_city].groupby("type").size()
    counts["nearby"] = j[~j.in_city].groupby("type").size()
    j["x"], j["y"] = j.geometry.x, j.geometry.y
    j["run_by"] = j.detail.str.split(" ").str[0].where(
        j["type"].isin(["Elementary schools", "Middle schools", "High schools", "Special education",
                     "Colleges & universities"]), "")
    places = pd.DataFrame(j[["run_by", "sector", "type", "name", "detail", "address", "borough", "neighborhood", "geoid", "in_city",
                             "lat", "lon", "x", "y", "source"]]).reset_index(drop=True)

    OUT.mkdir(parents=True, exist_ok=True)
    places.to_parquet(OUT / "places.parquet", index=False)
    park_edges().to_parquet(OUT / "park_edges.parquet", index=False)
    shapes = tracts.copy()
    shapes["geometry"] = shapes.geometry.simplify_coverage(60)
    shapes.to_crs(4326).to_parquet(OUT / "tracts.parquet")
    for col, file in (("borough", "boroughs"), ("neighborhood", "neighborhoods")):
        d = shapes[["borough", "neighborhood", "geometry"]].dissolve([*dict.fromkeys(["borough", col])]).reset_index()
        d.to_crs(4326).to_parquet(OUT / f"{file}.parquet")
    c = pd.DataFrame(counts).fillna(0).astype(int).reindex(TYPE_SECTOR)
    REPORT["moved onto the building"] = {
        s: {"share": round(float(ft.notna().sum() / n), 3), "median feet": round(float(ft.median()))} for s, (ft, n) in MOVED.items()}
    REPORT["counts"] = c.to_dict("index")
    REPORT["built"] = str(date.today())
    (OUT / "build_report.json").write_text(json.dumps(REPORT, indent=1))
    assert set(places[places.in_city].borough) == set(BOROUGHS)
    print(c.to_string())
    print({k: v for k, v in REPORT.items() if k != "counts"})


if __name__ == "__main__":
    build()
