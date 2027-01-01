"""Checks on the built tables against the raw sources and known facts."""
import json

import geopandas as gpd
import pandas as pd
import pytest

from build import school_levels, tidy
from config import BOROUGHS, RAW, SECTORS, TYPE_SECTOR
from geocode import clean_address, split_address

# Sensible ranges, from what is publicly known about the city.
RANGES = {"Hospitals": (50, 80), "Subway stations": (496, 496), "Step-free subway stations": (150, 200),
          "Commuter rail": (38, 45), "Ferry landings": (24, 30), "Bike share": (2000, 2700), "Bus stops": (11000, 15000),
          "Libraries": (210, 235), "Parks": (450, 650), "Firehouses": (210, 225), "Police stations": (77, 82), "Restaurants": (22000, 30000), "Supermarkets": (900, 1500), "Pharmacies": (1900, 2900), "Nursing homes": (155, 180), "Colleges & universities": (90, 140),
          "Elementary schools": (1300, 1900), "High schools": (600, 900)}


@pytest.fixture(scope="module")
def places(places):
    return places[places.in_city]


def test_nearby_places_are_marked():
    p = pd.read_parquet(RAW.parent / "processed/places.parquet")
    out = p[~p.in_city]
    assert len(out) and out.lon.min() > -73.92 and set(out.borough) == {"Outside NYC"}


def test_every_type_has_places(places):
    assert set(places["type"]) == set(TYPE_SECTOR)
    assert (places["type"].map(TYPE_SECTOR) == places.sector).all()


@pytest.mark.parametrize("kind", RANGES)
def test_counts_are_plausible(places, kind):
    lo, hi = RANGES[kind]
    assert lo <= (places["type"] == kind).sum() <= hi


def test_no_blanks(places):
    need = ["name", "borough", "neighborhood", "geoid", "lat", "lon", "x", "y"]
    assert places[need].notna().all().all() and (places.name.str.len() > 0).all()
    assert set(places.borough) == set(BOROUGHS)


def test_no_duplicates(places):
    p = places[places.sector != "Transportation"]
    assert not p.duplicated(["type", "name", "lat", "lon"]).any()


def test_borough_matches_source(places):
    """Our borough comes from the map; the city's file states its own. They must agree."""
    f = pd.DataFrame(json.loads((RAW / "facilities.json").read_text(encoding="utf-8")))
    f["lat"], f["lon"] = f.latitude.astype(float), f.longitude.astype(float)
    m = places[places.source == "NYC Facilities Database"].merge(
        f[["lat", "lon", "boro"]].drop_duplicates(["lat", "lon"]), on=["lat", "lon"])
    assert len(m) > 5000
    assert (m.borough.str.upper() == m.boro.str.upper()).mean() > .998


def test_state_county_matches(places):
    f = pd.DataFrame(json.loads((RAW / "pharmacies.json").read_text(encoding="utf-8")))
    f["lat"], f["lon"] = f.latitude.astype(float), f.longitude.astype(float)
    boro = {"NEW YORK": "Manhattan", "KINGS": "Brooklyn", "QUEENS": "Queens", "BRONX": "Bronx", "RICHMOND": "Staten Island"}
    m = places[places["type"] == "Pharmacies"].merge(f[["lat", "lon", "county"]].drop_duplicates(["lat", "lon"]), on=["lat", "lon"])
    assert (m.borough == m.county.str.upper().map(boro)).mean() > .99


def test_known_places(places):
    def boro(kind, name):
        return set(places[(places["type"] == kind) & places.name.str.contains(name)].borough)
    assert boro("Hospitals", "Wyckoff Heights") == {"Brooklyn"}
    assert boro("Ferry landings", "Greenpoint") == {"Brooklyn"}
    assert boro("Ferry landings", "Astoria") == {"Queens"}
    assert boro("Ferry landings", "Whitehall") == {"Manhattan"}
    assert boro("Commuter rail", "Yard|Facility|Belmont") == set()
    assert boro("Colleges & universities", "New Rochelle") == set()


def test_points_sit_in_their_tract(places, tracts):
    p = places[(places.sector != "Transportation") & (places["type"] != "Parks")].sample(3000, random_state=0)
    g = gpd.GeoDataFrame(p, geometry=gpd.points_from_xy(p.x, p.y), crs=2263)
    t = tracts.to_crs(2263).set_index("geoid").geometry.loc[g.geoid]
    assert (g.geometry.distance(t, align=False) < 200).all()


def test_tracts(tracts):
    assert len(tracts) == 2325 and tracts.geoid.is_unique and tracts.is_valid.all()
    assert 8_000_000 < tracts.population.sum() < 9_200_000


def test_colours_are_complete():
    assert len({s["color"] for s in SECTORS.values()}) == 6
    assert all(len(s["ramp"]) == 5 for s in SECTORS.values())


@pytest.mark.parametrize("factype,name,want", [
    ("K-8 SCHOOL - PUBLIC", "", ["Elementary schools", "Middle schools"]),
    ("SECONDARY SCHOOL - CHARTER", "", ["Middle schools", "High schools"]),
    ("K-12 ALL GRADES SCHOOL - PUBLIC, SPECIAL EDUCATION", "", ["Special education"]),
    ("CHARTER SCHOOL", "DREAM CHARTER HIGH SCHOOL", ["High schools"]),
    ("CHARTER SCHOOL", "BEDFORD STUY NEW BEGINNINGS CHS", []),
    ("CHARTER SCHOOL", "UNCOMMON OCEAN HILL CMS", ["Middle schools"]),
])
def test_school_levels(factype, name, want):
    assert school_levels(factype, name) == want


def test_addresses():
    assert clean_address("87 08 Justice Avenue, Suite 2") == "87-08 JUSTICE AVENUE"
    assert clean_address("136 E 64th St Fl 3") == "136 E 64TH ST"
    assert split_address("136 E 64TH ST") == split_address("136 EAST 64 STREET")
    assert split_address("136 E 64TH ST") != split_address("136 EAST 73 STREET")
    assert tidy("FACING HISTORY SCHOOL, THE") == "The Facing History School"


@pytest.mark.parametrize("a, b", [("8702 Justice Ave", "87-02 JUSTICE AVENUE"), ("136 E 64TH ST", "136 EAST 64 STREET"),
                                  ("2211A 65th St", "2211 65 ST"), ("1 Avenue of the Americas", "1 6TH AVE")])
def test_address_spellings_match(a, b):
    from pinpoint import keys
    k = keys(pd.Series([a, b]), pd.Series(["10001", "10001-1234"]))
    assert k.iloc[0].tolist() == k.iloc[1].tolist() and k.number[0] and k.street[0]


def test_snap_moves_only_exact_and_close():
    from pinpoint import snap
    # City Hall Park's 1 Centre St; the same address from miles away; an address that does not exist
    addr = pd.Series(["1 Centre St", "1 Centre St", "99999 Nowhere St"])
    lat, lon, ft = snap(pd.Series([40.7125, 40.85, 40.7]), pd.Series([-74.0035, -73.9, -74.0]), addr, pd.Series(["10007"] * 3))
    assert 0 < ft[0] < 2640 and abs(lat[0] - 40.713) < .002
    assert ft[1:].isna().all() and lat[1] == 40.85 and lat[2] == 40.7


def test_offices_stand_on_their_building(places):
    """Offices whose address the city knows sit at its surveyed point."""
    from pinpoint import keys, points
    n = pd.read_csv(RAW / "npi.csv", dtype=str, keep_default_na=False)
    want = keys(n.address, n.zip).merge(points(), on=["number", "street", "zip"])
    have = places[places.source == "National provider registry"]
    exact = set(zip(want.lat.round(5), want.lon.round(5)))
    assert pd.Series(list(zip(have.lat.round(5), have.lon.round(5)))).isin(exact).mean() > .85
