"""Read stops from schedule files, and count weekday buses per hour at each bus stop."""
import tempfile
import zipfile
from datetime import date, timedelta

import duckdb
import pandas as pd

from config import OUT, RAW

BUS = ["gtfs_b", "gtfs_bx", "gtfs_m", "gtfs_q", "gtfs_si", "gtfs_busco"]


def read(feed, table):
    with zipfile.ZipFile(RAW / f"{feed}.zip") as z:
        if f"{table}.txt" not in z.namelist():
            return pd.DataFrame()
        with z.open(f"{table}.txt") as f:
            return pd.read_csv(f, dtype=str, encoding="utf-8-sig")


def services_on(feed, day):
    """Service ids running on one date, after calendar exceptions."""
    ymd, on = day.strftime("%Y%m%d"), set()
    cal, exc = read(feed, "calendar"), read(feed, "calendar_dates")
    if len(cal):
        run = cal[(cal[day.strftime("%A").lower()] == "1") & (cal.start_date <= ymd) & (cal.end_date >= ymd)]
        on |= set(run.service_id)
    if len(exc):
        e = exc[exc.date == ymd]
        on = (on | set(e[e.exception_type == "1"].service_id)) - set(e[e.exception_type == "2"].service_id)
    return on


def typical_wednesday(start):
    """First Wednesday from `start` on which every bus feed runs at least 90% of its best Wednesday."""
    first = start + timedelta((2 - start.weekday()) % 7)
    days = [first + timedelta(7 * k) for k in range(8)]
    counts = {}
    for f in BUS:
        per = read(f, "trips").service_id.value_counts()
        counts[f] = [int(per.reindex(list(services_on(f, d))).fillna(0).sum()) for d in days]
    for k, d in enumerate(days):
        if all(c[k] >= .9 * max(c) > 0 for c in counts.values()):
            return d, {f: c[k] for f, c in counts.items()}
    raise RuntimeError(f"no Wednesday shared by all feeds: {counts}")


def bus_stops(day):
    con, parts = duckdb.connect(), []
    for f in BUS:
        trips = read(f, "trips")
        trips = trips[trips.service_id.isin(services_on(f, day))][["trip_id", "route_id"]]
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(RAW / f"{f}.zip") as z:
                path = z.extract("stop_times.txt", tmp)
            con.register("trips", trips)
            parts.append(con.execute(f"""
                select stop_id, trip_id, route_id, min(cast(split_part(departure_time, ':', 1) as int)) as hr
                from read_csv('{path}', all_varchar=true, header=true) join trips using (trip_id)
                group by all""").df())
    # The same trip can sit in two feeds, so count each trip once per stop.
    t = pd.concat(parts).drop_duplicates(["stop_id", "trip_id"])
    day_t = t[t.hr.between(7, 18)]
    out = pd.DataFrame({"routes": t.groupby("stop_id").route_id.agg(lambda s: ", ".join(sorted(set(s)))),
                        "per_hour": day_t.groupby("stop_id").size() / 12})
    out["per_hour"] = out.per_hour.fillna(0).round(1)
    stops = pd.concat([read(f, "stops") for f in BUS]).drop_duplicates("stop_id")
    return stops[["stop_id", "stop_name", "stop_lat", "stop_lon"]].merge(out, left_on="stop_id", right_index=True)


def stations(feed, day):
    """Stations a train or boat really serves on `day` (drops yards, event-only stops and shuttle buses)."""
    stops, trips, routes = read(feed, "stops"), read(feed, "trips"), read(feed, "routes")
    trips = trips[trips.service_id.isin(services_on(feed, day))]
    trips = trips[trips.route_id.isin(routes[routes.route_type.isin(["2", "4"])].route_id)]
    used = set(read(feed, "stop_times").merge(trips[["trip_id"]]).stop_id)
    if not used:
        raise RuntimeError(f"{feed}: no service on {day}")
    if "parent_station" in stops:
        up = dict(zip(stops.stop_id, stops.parent_station))
        used = {up[s] if isinstance(up[s], str) else s for s in used}
    return stops[stops.stop_id.isin(used)]


if __name__ == "__main__":
    day, trips = typical_wednesday(date.today() + timedelta(5))
    print("service day", day, trips)
    b = bus_stops(day)
    OUT.mkdir(parents=True, exist_ok=True)
    b.assign(service_day=str(day)).to_csv(RAW / "bus_stops.csv", index=False)
    print(len(b), "stops served;", (b.per_hour >= 6).sum(), "frequent"); print(b.per_hour.describe().to_string())
