"""Turn the OpenStreetMap file into a walking network: data/processed/streets.npz. Needs requirements-build.txt."""
import geopandas as gpd
import numpy as np
import osmium
import pandas as pd
import shapely
from pyproj import Transformer
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from config import CRS_FT, NEARBY_MILES, FT_PER_MILE, OUT, RAW

WALK = {"footway", "path", "pedestrian", "steps", "living_street", "residential", "service", "unclassified", "track", "road",
        "trunk", "primary", "secondary", "tertiary", "primary_link", "secondary_link", "tertiary_link", "cycleway", "bridleway"}
YES = {"yes", "designated", "permissive", "official"}
STEP = 200  # feet between points along a street, so any address is at most 100 ft from one
SMALLEST = 300  # pieces of network with fewer points are mapping leftovers


def walkable(t):
    """Streets and paths open to people on foot."""
    kind, foot = t.get("highway"), t.get("foot")
    if kind not in WALK or t.get("indoor") == "yes":
        return False
    if foot in YES:
        return True
    if foot is not None or t.get("access") in ("no", "private") or t.get("motorroad") == "yes":
        return False
    return kind not in ("cycleway", "bridleway") and not (kind == "trunk" and t.get("sidewalk") in (None, "no", "none"))


def read():
    """Every walkable way as a run of points: way number, point number, lon, lat."""
    way, node, lon, lat = [], [], [], []
    ways = osmium.FileProcessor(str(RAW / "streets.osm.pbf")).with_locations().with_filter(osmium.filter.KeyFilter("highway"))
    k = 0
    for w in ways:
        if not w.is_way() or not walkable(w.tags):
            continue
        at = [(n.ref, n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if len(at) < 2:
            continue
        r, a, b = zip(*at)
        way += [k] * len(at)
        node += r
        lon += a
        lat += b
        k += 1
    return np.array(way), np.array(node), np.array(lon), np.array(lat)


def area():
    """The city and a strip around it, without most of New Jersey."""
    t = gpd.read_parquet(OUT / "tracts.parquet").to_crs(CRS_FT).geometry
    city = shapely.union_all(t.simplify(200).buffer(3000).values)
    east = shapely.box(Transformer.from_crs(4326, CRS_FT, always_xy=True).transform(-73.92, 40.7)[0], 0, 2e6, 1e6)
    return city.union(t.union_all().simplify(500).buffer(NEARBY_MILES * FT_PER_MILE).intersection(east))


def build():
    way, node, lon, lat = read()
    x, y = Transformer.from_crs(4326, CRS_FT, always_xy=True).transform(lon, lat)
    zone = area()
    shapely.prepare(zone)
    inside = shapely.contains_xy(zone, x, y)
    ids, node = np.unique(node, return_inverse=True)
    nx, ny = np.zeros(len(ids)), np.zeros(len(ids))
    nx[node], ny[node] = x, y

    # Keep corners and dead ends; cut what lies between them into even steps.
    first = np.r_[True, way[1:] != way[:-1]]
    last = np.r_[first[1:], True]
    corner = (np.bincount(node) > 1)[node] | first | last
    joined = ~first[1:] & inside[1:] & inside[:-1]  # point i+1 continues from point i
    leg = np.where(joined, np.hypot(np.diff(x), np.diff(y)), 0)
    so_far = np.r_[0, np.cumsum(leg)]
    corner |= np.r_[True, ~joined] | np.r_[~joined, True]
    at = np.flatnonzero(corner)
    a, b = at[:-1], at[1:]
    ok = (way[a] == way[b]) & (so_far[b] > so_far[a])  # a break adds no length
    a, b = a[ok], b[ok]
    length = so_far[b] - so_far[a]
    parts = np.maximum(1, np.ceil(length / STEP)).astype(int)
    k = np.repeat(np.arange(len(a)), parts - 1)
    step = np.arange(len(k)) - np.repeat(np.r_[0, np.cumsum(parts - 1)[:-1]], parts - 1) + 1
    along = so_far[a][k] + step * (length / parts)[k]
    # positions measured along the whole file, so one lookup places every new point
    i = np.searchsorted(so_far, along, side="right") - 1
    f = (along - so_far[i]) / np.maximum(so_far[i + 1] - so_far[i], 1e-9)
    mx, my = x[i] + f * (x[i + 1] - x[i]), y[i] + f * (y[i + 1] - y[i])

    n0 = len(ids)
    new = n0 + np.arange(len(k))
    start = np.r_[0, np.cumsum(parts - 1)[:-1]]
    some = parts > 1
    u = np.r_[node[a], new]
    v = np.r_[np.where(some, n0 + start, node[b]), np.where(step == parts[k] - 1, node[b][k], new + 1)]
    w = np.r_[length / parts, (length / parts)[k]]
    px, py = np.r_[nx, mx], np.r_[ny, my]

    n = len(px)
    _, part = connected_components(coo_matrix((w, (u, v)), (n, n)), directed=False)
    good = np.bincount(part)[part] >= SMALLEST
    number = np.cumsum(good) - 1
    e = good[u] & (u != v)
    u, v, w = number[u[e]], number[v[e]], w[e]
    d = pd.DataFrame({"u": np.minimum(u, v), "v": np.maximum(u, v), "w": np.round(w).clip(1)}).groupby(["u", "v"], as_index=False).w.min()
    px, py = px[good], py[good]
    np.savez_compressed(OUT / "streets.npz", x=px.round().astype("int32"), y=py.round().astype("int32"),
                        u=d.u.to_numpy("int32"), v=d.v.to_numpy("int32"), feet=d.w.to_numpy("uint16"))
    print(f"streets: {len(px):,} points, {len(d):,} links, {d.w.sum() / FT_PER_MILE:,.0f} miles, {len(np.unique(part[good]))} separate pieces")


if __name__ == "__main__":
    build()
