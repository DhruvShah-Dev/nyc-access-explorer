"""Move pins from the middle of the street onto the building, using the city's surveyed address points.

Most sources only estimate a position along the block. The city has a surveyed point for every address.
A pin moves only when house number, street and ZIP all match.
"""
import re
from functools import lru_cache

import numpy as np
import pandas as pd
import pyproj

from config import CRS_FT, RAW
from geocode import WORDS, clean_address

MAX_MOVE_FT = 2640  # a bigger jump means one of the two sources is wrong, so the original stays
SHORT = {**WORDS, "TERR": "TER", "TERRACE": "TER", "CONCOURSE": "CONC", "CIRCLE": "CIR", "CRESCENT": "CRES", "ALLEY": "ALY",
         "GARDENS": "GDNS", "HEIGHTS": "HTS", "HILL": "HL", "LOOP": "LOOP", "POINT": "PT", "BRIDGE": "BRG", "PKWAY": "PKWY",
         "BVLD": "BLVD", "BL": "BLVD", "BLV": "BLVD", "BOUL": "BLVD", "TPK": "TPKE", "TNPK": "TPKE", "PLZA": "PLZ", "STR": "ST",
         "AVENEU": "AVE", "AVNUE": "AVE", "AVENU": "AVE", "FT": "FORT", "MT": "MOUNT", "ELEVENTH": "11", "TWELFTH": "12"}
# Streets known by two names: everyday form -> the city's form
SAME = {"AVE OF THE AMERICAS": "6 AVE", "AVE OF AMERICAS": "6 AVE", "GRAND CONCOURSE": "GRAND CONC", "CPW": "CENTRAL PARK WEST",
        "ADAM CLAYTON POWELL JR BLVD": "7 AVE", "FREDERICK DOUGLASS BLVD": "8 AVE", "MALCOLM X BLVD": "LENOX AVE"}


@lru_cache(None)
def street(s):
    s = re.sub(r"\b(\d+)(ST|ND|RD|TH)\b", r"\1", re.sub(r"[.']", "", s.upper()))
    s = " ".join(SHORT.get(w, w) for w in s.replace("-", " ").split())
    return SAME.get(s, s)


def keys(address, zip_code):
    """'63-108 Saunders St, Suite 2' -> number 63108, street SAUNDERS ST, plus the ZIP."""
    a = address.fillna("").map(clean_address).str.extract(r"^(\d[\d-]*)([A-Z]?)\s+(.*)$").fillna("")
    return pd.DataFrame({"number": a[0].str.replace("-", ""), "street": a[2].map(street),
                         "zip": zip_code.fillna("").astype(str).str[:5]}, index=address.index)


@lru_cache(None)
def points():
    p = pd.read_csv(RAW / "address_points.csv", dtype=str, keep_default_na=False)
    p = pd.DataFrame({"number": p.house_number.str.replace("-", ""), "street": p.full_street_name.map(street), "zip": p.zipcode,
                      "extra": p.house_number_suffix, "at": p.the_geom})
    # The plain number comes before 12A, 12B and so on.
    p = p[p.number != ""].sort_values("extra", kind="stable").drop_duplicates(["number", "street", "zip"])
    xy = p.pop("at").str.extract(r"\((\S+) (\S+)\)").astype(float)
    return p.drop(columns="extra").assign(lat=xy[1], lon=xy[0])


def snap(lat, lon, address, zip_code):
    """New (lat, lon, moved_feet). Rows without an exact address match are returned unchanged."""
    lat, lon = pd.to_numeric(lat, errors="coerce"), pd.to_numeric(lon, errors="coerce")
    m = keys(address, zip_code).merge(points(), on=["number", "street", "zip"], how="left").set_index(lat.index)
    t = pyproj.Transformer.from_crs(4326, CRS_FT, always_xy=True)
    x0, y0 = t.transform(lon.to_numpy(), lat.to_numpy())
    x1, y1 = t.transform(m.lon.to_numpy(), m.lat.to_numpy())
    moved = pd.Series(np.hypot(np.asarray(x1) - x0, np.asarray(y1) - y0), index=lat.index)
    use = m.lat.notna() & (lat.isna() | (moved <= MAX_MOVE_FT))
    return lat.mask(use, m.lat), lon.mask(use, m.lon), moved.where(use)
