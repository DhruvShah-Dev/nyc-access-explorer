"""Turn provider addresses into coordinates. Results are cached, so reruns only send new addresses.

1. US Census batch geocoder. 2. NYC Planning GeoSearch for whatever Census misses.
"""
import csv
import io
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from config import RAW

CACHE = RAW / "geocoded.csv"
UNIT = re.compile(r"[,\s]+(STE|SUITE|FL|FLR|FLOOR|RM|ROOM|UNIT|BSMT|BASEMENT|LOBBY|PH|LL|GROUND|GRD|\d+(ST|ND|RD|TH) (FL|FLR|FLOOR))\b.*$|\s*#.*$")
HOME = re.compile(r"\b(?:APT|APARTMENT)\b")
WORDS = {"FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5", "SIXTH": "6", "SEVENTH": "7",
         "EIGHTH": "8", "NINTH": "9", "TENTH": "10", "E": "EAST", "W": "WEST", "N": "NORTH", "S": "SOUTH",
         "AV": "AVE", "AVENUE": "AVE", "STREET": "ST", "ROAD": "RD", "BOULEVARD": "BLVD", "PLACE": "PL",
         "PARKWAY": "PKWY", "DRIVE": "DR", "LANE": "LN", "COURT": "CT", "TURNPIKE": "TPKE", "HIGHWAY": "HWY",
         "PLAZA": "PLZ", "SQUARE": "SQ", "TERRACE": "TER", "EXPRESSWAY": "EXPY", "B'WAY": "BROADWAY", "SAINT": "ST"}


def clean_address(a):
    a = re.sub(r"\s+", " ", str(a).upper().replace(".", "")).strip()
    a = re.sub(r"^(\d{2,3}) (\d{2}) (?=\S)(?!ST\b|AVE)", r"\1-\2 ", a)  # Queens: '87 08 JUSTICE AVE'
    return UNIT.sub("", a).strip(" ,")


def split_address(a):
    """'136 E 64TH ST' -> ('136', 'EAST 64 ST'), so two spellings of one address compare equal."""
    number, _, street = a.upper().replace(".", "").strip().partition(" ")
    street = re.sub(r"\b(\d+)(ST|ND|RD|TH)\b", r"\1", street)
    return re.sub(r"\D", "", number), " ".join(WORDS.get(w, w) for w in street.split())


def census(chunk):
    buf = io.StringIO()
    csv.writer(buf).writerows((i, a, "New York", "NY", z) for i, a, z in chunk)
    r = requests.post("https://geocoding.geo.census.gov/geocoder/locations/addressbatch",
                      files={"addressFile": ("a.csv", buf.getvalue())},
                      data={"benchmark": "Public_AR_Current"}, timeout=280)
    r.raise_for_status()
    out = {}
    for row in csv.reader(io.StringIO(r.text)):
        if len(row) < 6 or row[2] != "Match":
            continue
        _, asked, z = chunk[int(row[0]) - chunk[0][0]]
        # Census may correct a street's spelling, but must keep the house number and ZIP.
        if row[4].strip()[-5:] == z and split_address(row[4])[0] == split_address(asked)[0]:
            lon, lat = row[5].split(",")
            out[int(row[0])] = (float(lat), float(lon), "census")
    return out


def geosearch(job):
    i, a, z = job
    try:
        r = requests.get("https://geosearch.planninglabs.nyc/v2/search",
                         params={"text": f"{a}, NY {z}", "size": 1}, timeout=30)
        f = r.json()["features"][0]
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return i, None
    p = f["properties"]
    # GeoSearch swaps in a different street when unsure, so number, street and ZIP must all agree.
    ok = p.get("postalcode") == z and \
        split_address(f"{p.get('housenumber', '')} {p.get('street', '')}") == split_address(a)
    lon, lat = f["geometry"]["coordinates"]
    return i, ((lat, lon, "geosearch") if ok else None)


def geocode(pairs):
    """pairs: DataFrame with address_clean, zip. Returns cache with lat, lon, method ('none' = not found)."""
    cache = pd.read_csv(CACHE, dtype={"zip": str}) if CACHE.exists() else \
        pd.DataFrame(columns=["address_clean", "zip", "lat", "lon", "method"])
    todo = pairs.drop_duplicates().merge(cache[["address_clean", "zip"]], how="left", indicator=True)
    todo = todo[todo._merge == "left_only"]
    jobs = [(i, a, z) for i, (a, z) in enumerate(zip(todo.address_clean, todo.zip))]
    if not jobs:
        return cache
    found = {}
    with ThreadPoolExecutor(6) as ex:
        for part in ex.map(census, [jobs[k:k + 400] for k in range(0, len(jobs), 400)]):
            found.update(part)
    with ThreadPoolExecutor(8) as ex:
        for i, hit in ex.map(geosearch, [j for j in jobs if j[0] not in found]):
            if hit:
                found[i] = hit
    new = pd.DataFrame([(a, z, *found.get(i, (None, None, "none"))) for i, a, z in jobs], columns=cache.columns)
    cache = new if cache.empty else pd.concat([cache, new], ignore_index=True)
    cache.to_csv(CACHE, index=False)
    return cache


if __name__ == "__main__":
    npi = pd.read_csv(RAW / "npi.csv", dtype=str, keep_default_na=False)
    npi = npi[~npi.address.str.upper().str.contains(HOME)]
    npi["address_clean"] = npi.address.map(clean_address)
    print(geocode(npi[["address_clean", "zip"]]).method.value_counts().to_string())
