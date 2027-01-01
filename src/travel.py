"""Walking and transit minutes from every tract to the nearest place of each kind. Starts from real addresses. Run after build.py; needs requirements-build.txt.

Transit follows the real timetables: it replays every subway and bus movement on a normal Wednesday for several starting
times between 10am and noon, and averages the results.
"""
import json
from datetime import date

import geopandas as gpd
import numba as nb
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import pinpoint
from config import CRS_FT, FT_PER_MILE, OUT, SCHOOLS, STARTS_PER_TRACT, TRAVEL, TYPE_SECTOR
from gtfs import BUS, read, services_on
from walk import FT_PER_MINUTE, Streets

STARTS = range(600, 720, 15)  # minutes after midnight
LONGEST = 150  # minutes a trip may take
TO_STOP = 20  # most minutes on foot to or from a stop
CHANGE = 5  # most minutes on foot between two stops
DETOUR = 1.25  # a walk between two stops is about this much longer than a straight line
IN_STATION = 2  # minutes from the street to the platform; also the least time to change trains
AT_STOP = 1  # minutes to spare when boarding a bus
# The Staten Island Ferry has no schedule file here: every 30 minutes at midday, 25 minutes to cross, between these two stations.
FERRY = ("subway S31", "subway 142", 30, 25)


@nb.njit
def spread(ptr, to, feet, nodes, gaps, limit, dist, label):
    """Dijkstra from many starting points at once; `label` says which one is nearest."""
    dist[:] = np.inf
    label[:] = -1
    size, cap = 0, 1024
    hd, hn = np.empty(cap), np.empty(cap, np.int32)

    for i in range(len(nodes) + 1):
        if i < len(nodes):  # add every start, then empty the heap
            if gaps[i] >= dist[nodes[i]]:
                continue
            dist[nodes[i]], label[nodes[i]] = gaps[i], i
            add_d, add_n = gaps[i], nodes[i]
            if size == cap:
                cap *= 2
                hd, hn = np.append(hd, np.empty(size)), np.append(hn, np.empty(size, np.int32))
            k = size
            size += 1
            while k and hd[(k - 1) >> 1] > add_d:
                hd[k], hn[k] = hd[(k - 1) >> 1], hn[(k - 1) >> 1]
                k = (k - 1) >> 1
            hd[k], hn[k] = add_d, add_n
            continue
        while size:
            d, n = hd[0], hn[0]
            size -= 1
            ld, ln, k = hd[size], hn[size], 0
            while 2 * k + 1 < size:
                c = 2 * k + 1
                if c + 1 < size and hd[c + 1] < hd[c]:
                    c += 1
                if hd[c] >= ld:
                    break
                hd[k], hn[k] = hd[c], hn[c]
                k = c
            hd[k], hn[k] = ld, ln
            if d > dist[n]:
                continue
            if d > limit:
                break
            for e in range(ptr[n], ptr[n + 1]):
                m, nd = to[e], d + feet[e]
                if nd < dist[m]:
                    dist[m], label[m] = nd, label[n]
                    if size == cap:
                        cap *= 2
                        hd, hn = np.append(hd, np.empty(size)), np.append(hn, np.empty(size, np.int32))
                    k = size
                    size += 1
                    while k and hd[(k - 1) >> 1] > nd:
                        hd[k], hn[k] = hd[(k - 1) >> 1], hn[(k - 1) >> 1]
                        k = (k - 1) >> 1
                    hd[k], hn[k] = nd, m


@nb.njit(parallel=True)
def from_groups(ptr, to, feet, starts, nodes, gaps, limit, at, at_gap):
    """One run per group of starting points; feet and nearest start at each of the `at` points."""
    groups = len(starts) - 1
    out, who = np.empty((groups, len(at)), np.float32), np.empty((groups, len(at)), np.int32)
    threads = nb.get_num_threads()
    for t in nb.prange(threads):
        dist, label = np.empty(len(ptr) - 1, np.float64), np.empty(len(ptr) - 1, np.int32)
        for g in range(t, groups, threads):
            a, b = starts[g], starts[g + 1]
            spread(ptr, to, feet, nodes[a:b], gaps[a:b], limit, dist, label)
            for i in range(len(at)):
                out[g, i], who[g, i] = dist[at[i]] + at_gap[i], label[at[i]]
    return out, who


@nb.njit(parallel=True)
def ride(dep, arr, a, b, trip, trips, slack, cptr, cto, cmin, reach, starts, longest, walk_kind, direct):
    """Replay the day's movements in time order for each starting address and time.

    reach: minutes on foot address -> stop. walk_kind: minutes stop -> nearest place of each kind. direct: address -> place on foot.
    Returns average minutes per address and kind, and the stop left at on the trip closest to that average (-1 = walked).
    """
    tracts, stops, kinds = reach.shape[0], reach.shape[1], walk_kind.shape[0]
    total, stop = np.zeros((tracts, kinds), np.float32), np.full((tracts, kinds), -1, np.int32)
    first = np.searchsorted(dep, starts)
    for t in nb.prange(tracts):
        each, where = np.empty((len(starts), kinds)), np.empty((len(starts), kinds), np.int32)
        for s in range(len(starts)):
            t0 = starts[s]
            here = np.full(stops, np.inf)  # earliest time at the stop, by foot or vehicle
            ready = np.full(stops, np.inf)  # earliest time able to board there
            for j in range(stops):
                if reach[t, j] < np.inf:
                    here[j] = t0 + reach[t, j]
                    ready[j] = here[j] + slack[j]
            on = np.zeros(trips, np.bool_)
            for c in range(first[s], len(dep)):
                if dep[c] > t0 + longest:
                    break
                if not on[trip[c]]:
                    if ready[a[c]] > dep[c]:
                        continue
                    on[trip[c]] = True
                j = b[c]
                if arr[c] < here[j]:
                    here[j] = arr[c]
                    ready[j] = min(ready[j], arr[c] + slack[j])
                    for e in range(cptr[j], cptr[j + 1]):
                        k, at = cto[e], arr[c] + cmin[e]
                        if at < here[k]:
                            here[k] = at
                            ready[k] = min(ready[k], at + slack[k])
            for k in range(kinds):
                best, who = direct[k, t], -1
                for j in range(stops):
                    v = here[j] - t0 + walk_kind[k, j]
                    if v < best:
                        best, who = v, j
                each[s, k], where[s, k] = best, who
        for k in range(kinds):
            m = each[:, k].mean()
            total[t, k] = m
            stop[t, k] = where[np.argmin(np.abs(each[:, k] - m)), k]
    return total, stop


def service_day():
    """The normal Wednesday that build.py chose."""
    return date.fromisoformat(json.loads((OUT / "build_report.json").read_text())["bus frequency measured on"])


def clock(s):
    h = s.str.split(":", expand=True).astype(float)
    return h[0] * 60 + h[1] + h[2] / 60


def timetable(day):
    """Stops, and every move of every train and bus from one stop to the next, between the first start and the last arrival."""
    stops, moves = [], []
    for f in ["gtfs_subway", *BUS]:
        trips = read(f, "trips")
        trips = trips[trips.service_id.isin(services_on(f, day))].trip_id
        t = read(f, "stop_times")
        t = t[t.trip_id.isin(set(trips))][["trip_id", "stop_id", "arrival_time", "departure_time", "stop_sequence"]]
        s = read(f, "stops")
        if "parent_station" in s:  # both platforms of a subway station are one stop
            up = s.set_index("stop_id").parent_station.dropna()
            t["stop_id"] = t.stop_id.map(up).fillna(t.stop_id)
        t["stop_id"] = f.replace("gtfs_subway", "subway ") * (f == "gtfs_subway") + t.stop_id
        s["stop_id"] = "subway " * (f == "gtfs_subway") + s.stop_id
        t["arr"], t["dep"] = clock(t.arrival_time), clock(t.departure_time)
        moves.append(t.assign(seq=t.stop_sequence.astype(int))[["trip_id", "stop_id", "arr", "dep", "seq"]])
        stops.append(s[["stop_id", "stop_lat", "stop_lon"]])
    # The same trip can sit in two bus files.
    m = pd.concat(moves).drop_duplicates(["trip_id", "seq"]).sort_values(["trip_id", "seq"], ignore_index=True)
    same = (m.trip_id == m.trip_id.shift(-1)).to_numpy()
    c = pd.DataFrame({"trip": pd.factorize(m.trip_id)[0], "a": m.stop_id, "b": m.stop_id.shift(-1), "dep": m.dep, "arr": m.arr.shift(-1), "seq": m.seq})[same]
    one, two, every, cross = FERRY
    sail = np.arange(STARTS[0], STARTS[-1] + LONGEST, every, float)
    boats = pd.DataFrame({"trip": len(m) + np.arange(2 * len(sail)), "a": [one] * len(sail) + [two] * len(sail), "b": [two] * len(sail) + [one] * len(sail),
                          "dep": np.r_[sail, sail], "arr": np.r_[sail, sail] + cross, "seq": 0})
    c = pd.concat([c, boats], ignore_index=True)
    c = c[(c.dep >= STARTS[0]) & (c.dep <= STARTS[-1] + LONGEST)].sort_values(["dep", "arr", "trip", "seq"], ignore_index=True)
    s = pd.concat(stops).drop_duplicates("stop_id")
    s = s[s.stop_id.isin(set(c.a) | set(c.b))].reset_index(drop=True)
    p = gpd.GeoSeries(gpd.points_from_xy(s.stop_lon.astype(float), s.stop_lat.astype(float)), crs=4326).to_crs(CRS_FT)
    s["x"], s["y"] = p.x, p.y
    number = pd.Series(s.index, index=s.stop_id)
    c["a"], c["b"], c["trip"] = c.a.map(number), c.b.map(number), pd.factorize(c.trip)[0]
    return s, c


def changes(stops):
    """Walks between stops a few minutes apart, and the subway's own times for changing trains."""
    xy = stops[["x", "y"]].to_numpy()
    i, j = cKDTree(xy).query_pairs(CHANGE * FT_PER_MINUTE / DETOUR, output_type="ndarray").T
    d = np.hypot(*(xy[i] - xy[j]).T) * DETOUR / FT_PER_MINUTE
    subway = stops.stop_id.str.startswith("subway ").to_numpy()
    d += np.where(subway[i], IN_STATION / 2, 0) + np.where(subway[j], IN_STATION / 2, 0)
    t = read("gtfs_subway", "transfers")
    number = pd.Series(stops.index, index=stops.stop_id)
    a, b = ("subway " + t.from_stop_id).map(number), ("subway " + t.to_stop_id).map(number)
    ok = (a.notna() & b.notna() & (a != b)).to_numpy()
    w = pd.DataFrame({"a": np.r_[i, j, a[ok]], "b": np.r_[j, i, b[ok]],
                      "m": np.r_[d, d, (pd.to_numeric(t.min_transfer_time).fillna(180) / 60)[ok] - IN_STATION / 2]}).astype({"a": int, "b": int})
    w = w.groupby(["a", "b"], as_index=False).m.min()
    return np.searchsorted(w.a, np.arange(len(stops) + 1)), w.b.to_numpy("int32"), w.m.clip(0).to_numpy()


def groups(places, edges):
    """Every kind of place, and schools split by who runs them."""
    for k in TYPE_SECTOR:
        p = edges if k == "Parks" else places[places["type"] == k]
        yield k, "All", p
        if k in SCHOOLS:
            for r in ("Public", "Charter", "Private"):
                yield k, r, p[p.run_by == r]


def addresses(tracts):
    """A few addresses spread evenly over each tract, in tract order. The most central one comes first."""
    a = pinpoint.points()
    g = gpd.GeoDataFrame(geometry=gpd.points_from_xy(a.lon, a.lat), crs=4326).to_crs(CRS_FT)
    j = gpd.sjoin(g, tracts[["geoid", "geometry"]].to_crs(CRS_FT))
    j = j[~j.index.duplicated()]
    j["order"] = j.geometry.hilbert_distance()  # neighbors on this curve are neighbors on the map
    spots = {k: np.column_stack([d.geometry.x, d.geometry.y]) for k, d in j.sort_values("order").groupby("geoid")}
    out = []
    for t in tracts.itertuples():
        xy = spots.get(t.geoid, np.array([[t.x, t.y]]))  # no address: nobody lives there
        xy = xy[((np.arange(STARTS_PER_TRACT) + .5) / STARTS_PER_TRACT * len(xy)).astype(int)]
        off = np.hypot(*(xy[:, None] - xy).transpose(2, 0, 1)).sum(1)
        out.append(xy[np.argsort(off, kind="stable")])
    d = pd.DataFrame(np.concatenate(out), columns=["x", "y"])
    d.insert(0, "geoid", np.repeat(tracts.geoid.to_numpy(), STARTS_PER_TRACT))
    return d


def per_tract(v):
    """Average of a tract's addresses, leaving out any with no way there."""
    v = v.reshape(-1, STARTS_PER_TRACT)
    ok = np.isfinite(v)
    return np.where(ok.any(1), np.where(ok, v, 0).sum(1) / np.maximum(ok.sum(1), 1), np.inf)


def share(v, good):
    return (v.reshape(-1, STARTS_PER_TRACT) <= good).mean(1)


def main():
    nb.set_num_threads(max(1, nb.get_num_threads() - 4))  # leave room for the rest of the computer
    net = Streets()
    g = net.graph
    ptr, to, feet = g.indptr, g.indices.astype("int32"), g.data.astype("float64")
    tracts = gpd.read_parquet(OUT / "tracts.parquet")
    places, edges = pd.read_parquet(OUT / "places.parquet"), pd.read_parquet(OUT / "park_edges.parquet")
    day = service_day()
    stops, moves = timetable(day)
    print(f"timetable for {day}: {len(stops):,} stops, {len(moves):,} moves")

    homes = addresses(tracts)
    home, home_gap = net.snap(homes.x, homes.y)
    at, at_gap = net.snap(stops.x, stops.y)
    kinds = list(groups(places, edges))
    starts = np.r_[0, np.cumsum([len(p) for _, _, p in kinds])]
    nodes, gaps = net.snap(np.concatenate([p.x for _, _, p in kinds]), np.concatenate([p.y for _, _, p in kinds]))
    names = np.concatenate([p.name for _, _, p in kinds])
    spots, spot_gap = np.r_[home, at], np.r_[home_gap, at_gap]
    far, who = from_groups(ptr, to, feet, starts, nodes, gaps, np.inf, spots, spot_gap)
    far = far / FT_PER_MINUTE
    n = len(homes)
    direct, walk_kind = far[:, :n], far[:, n:]

    one = np.arange(n + 1)
    reach, _ = from_groups(ptr, to, feet, one, home, home_gap, 5. * FT_PER_MILE, spots, spot_gap)
    reach = reach / FT_PER_MINUTE
    between, reach = reach[::STARTS_PER_TRACT, :n].copy(), reach[:, n:].copy()  # from the central address of each tract
    reach[reach > TO_STOP] = np.inf
    out_walk = np.where(walk_kind > TO_STOP, np.inf, walk_kind)
    subway = stops.stop_id.str.startswith("subway ").to_numpy()
    out_walk = out_walk + np.where(subway, IN_STATION / 2, 0)

    total, stop = ride(moves.dep.to_numpy(), moves.arr.to_numpy(), moves.a.to_numpy("int32"), moves.b.to_numpy("int32"),
                       moves.trip.to_numpy("int32"), int(moves.trip.max()) + 1, np.where(subway, IN_STATION, AT_STOP).astype(float),
                       *changes(stops), reach.astype("float64"), np.array(STARTS, float), float(LONGEST), out_walk.astype("float64"), direct.astype("float64"))
    rows = []
    for k, (kind, run_by, _) in enumerate(kinds):
        by_foot = who[k, :n]
        by_ride = np.where(stop[:, k] < 0, by_foot, who[k, n:][stop[:, k]])
        pick = names[starts[k]:starts[k + 1]]
        rows.append(pd.DataFrame({"geoid": tracts.geoid, "type": kind, "run_by": run_by}))
        for m, v, to_ in (("walk", direct[k], by_foot), ("transit", total[:, k], by_ride)):
            good = next(x["good"] for x in TRAVEL.values() if x["column"] == m)
            rows[-1] = rows[-1].assign(**{m: per_tract(v).round(2), f"{m}_close": share(v, good), f"{m}_to": pick[to_[::STARTS_PER_TRACT]]})
        if run_by == "All":
            homes[kind] = direct[k].round(1)
    d = pd.concat(rows, ignore_index=True)
    small = {c: "float32" for c in d.columns if d[c].dtype == "float64"}
    d.astype({"type": "category", "run_by": "category", **small}).to_parquet(OUT / "travel.parquet", index=False, compression="zstd")
    homes.round({"x": 0, "y": 0}).astype({c: "float32" for c in homes.columns[1:]}).to_parquet(OUT / "homes.parquet", index=False, compression="zstd")
    between[between > 5 * FT_PER_MILE / FT_PER_MINUTE] = np.inf
    np.savez_compressed(OUT / "between.npz", halves=np.where(np.isinf(between), 255, np.round(between * 2)).astype("uint8"))
    print(f"travel: {len(d):,} rows; median walk {d.walk.median():.1f} min, transit {d.transit.median():.1f} min; no route: {np.isinf(d.walk).sum()}")


if __name__ == "__main__":
    main()
