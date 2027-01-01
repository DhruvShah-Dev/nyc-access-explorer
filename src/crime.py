"""Crimes reported to the NYPD: the latest 12 months and the 12 before, placed in a census tract.

Rape and other sex crimes are left out. To protect victims the police place them at the station house,
so mapping them would show where stations are, not where the crimes happened.
"""
import geopandas as gpd
import numpy as np
import pandas as pd

from config import CRIMES, CRS_FT, MAJOR, OUT, OUTSIDE, RAW, VIOLENT

SEX_CRIMES = ["RAPE", "SEX CRIMES"]
PLACES = [("Subway & bus", "TRANSIT|SUBWAY|BUS STOP|BUS \\("), ("Home", "RESID|DWELL|HOUSING|HOTEL|SHELTER"),
          ("Bar & restaurant", "BAR|RESTAURANT|FAST FOOD|SOCIAL CLUB"),
          ("Shop", "STORE|SHOP|GROCERY|BODEGA|BOUTIQUE|SUPERMARKET|MARKET|SALON|LAUNDR|JEWEL|GAS STATION|COMMERCIAL|BANK|CHECK CASH"),
          ("Park", "PARK/|PLAYGROUND"), ("Street", "STREET|HIGHWAY|BRIDGE|TUNNEL|PARKING|VEHICLE")]


def reports():
    """One row per report, both years, with a plain crime name. Felonies outside the named types stay as 'Other felony'."""
    d = pd.read_csv(RAW / "crime.csv", dtype=str, keep_default_na=False)
    d = d[~d.ofns_desc.isin(SEX_CRIMES)]
    d["kind"] = ""
    for kind, (level, names) in CRIMES.items():
        d.loc[d.ofns_desc.isin(names) & d.law_cat_cd.isin(level), "kind"] = kind
    felony = d.law_cat_cd == "FELONY"
    d["kind"] = d.kind.where(d.kind != "", np.where(felony, "Other felony", ""))
    d = d[d.kind != ""].assign(felony=felony)
    d = d.rename(columns={"rpt_dt": "date", "cmplnt_fr_tm": "time", "prem_typ_desc": "where", "boro_nm": "borough"})

    s = pd.read_csv(RAW / "shootings.csv", dtype=str, keep_default_na=False)
    s = s.rename(columns={"occur_date": "date", "occur_time": "time", "boro": "borough"}).assign(kind="Shootings", felony=False)
    s["where"] = s.location_desc + " " + s.loc_classfctn_desc
    d = pd.concat([d, s])[["kind", "felony", "date", "time", "where", "borough", "latitude", "longitude"]].reset_index(drop=True)

    a, b = pd.to_numeric(d.latitude, errors="coerce"), pd.to_numeric(d.longitude, errors="coerce")
    d["lat"], d["lon"] = a.where(a > 0, b), b.where(a > 0, a)  # the shootings file swaps the two before 2026
    d["date"] = pd.to_datetime(d.date)
    end = d[d.kind != "Shootings"].date.max()
    start = end + pd.Timedelta(days=1) - pd.DateOffset(years=1)
    d = d[(d.date <= end) & (d.date >= start - pd.DateOffset(years=1))]
    d["recent"] = d.date >= start
    d["month"] = d.date.dt.to_period("M").dt.to_timestamp()
    d["hour"] = pd.to_numeric(d.time.str[:2], errors="coerce")
    w, d["place"] = d["where"].str.upper(), "Other"
    for name, words in reversed(PLACES):
        d.loc[w.str.contains(words), "place"] = name
    d.loc[w.str.replace("(NULL)", "").str.strip().eq(""), "place"] = "Not stated"
    d["borough"] = d.borough.str.title()
    return d.drop(columns=["latitude", "longitude", "time", "where", "date"])


def located(d, tracts):
    """Add the tract. Reports with no usable position keep their borough but no tract."""
    spot = d[["lat", "lon"]].drop_duplicates()
    spot = spot[spot.lat.between(40.4, 41) & spot.lon.between(-74.4, -73.6)]
    g = gpd.GeoDataFrame(spot, geometry=gpd.points_from_xy(spot.lon, spot.lat), crs=4326).to_crs(CRS_FT)
    # Streets are often tract borders, so a point can fall a few feet off.
    j = gpd.sjoin_nearest(g, tracts[["geoid", "neighborhood", "borough", "geometry"]], max_distance=300)
    j = j[~j.index.duplicated()].assign(x=lambda f: f.geometry.x, y=lambda f: f.geometry.y).rename(columns={"borough": "in_borough"})
    out = d.merge(pd.DataFrame(j[["lat", "lon", "geoid", "neighborhood", "in_borough", "x", "y"]]), on=["lat", "lon"], how="left")
    blank = ~out.borough.isin(tracts.borough.unique())
    out.loc[blank, "borough"] = out.in_borough
    out["borough"] = out.borough.fillna(OUTSIDE)
    # The map is the judge of which neighborhood; a few reports carry another borough's name.
    out["borough"] = out.in_borough.fillna(out.borough)
    return out.drop(columns="in_borough")


def build(tracts):
    d = located(reports(), tracts)
    for c in ("kind", "borough", "place", "geoid", "neighborhood"):
        d[c] = d[c].astype("category")
    OUT.mkdir(parents=True, exist_ok=True)
    d.to_parquet(OUT / "crime.parquet", index=False)
    return d


def pick(d, kind):
    return d[d.kind.isin(MAJOR)] if kind == "All major crimes" else d[d.kind == kind]


def per_tract(d):
    """Felonies and violent crimes in the latest 12 months, by tract."""
    r = d[d.recent & d.geoid.notna()]
    return pd.DataFrame({"felonies": r[r.felony].groupby("geoid", observed=True).size(),
                         "violent": r[r.kind.isin(VIOLENT)].groupby("geoid", observed=True).size()})
