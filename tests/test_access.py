"""Checks on walking and transit times."""
import numpy as np
import pandas as pd
import pytest
from scipy.spatial import cKDTree

import walk
import whatif
from access import reach, roll_up
from config import FT_PER_MILE, SCHOOLS, STARTS_PER_TRACT, TRAVEL, TYPE_SECTOR


@pytest.fixture(scope="session")
def travel():
    return walk.table()


@pytest.fixture(scope="session")
def homes():
    return walk.homes()


@pytest.fixture(scope="session")
def net():
    return walk.Streets()


def test_bands_and_rollup():
    t = pd.DataFrame({"geoid": ["a", "b", "c", "d"], "borough": "X", "population": [100, 300, 0, 100]})
    d = pd.DataFrame({"geoid": t.geoid, "type": "K", "run_by": "All", "walk": [4, 24, 200, np.inf], "walk_close": [1, .5, 0, 0], "walk_to": "P"})
    a = reach(t, d, "K")
    assert a.band.astype(str).tolist() == ["Under 5 min", "20–40", "Over 40", "Over 40"]
    r = roll_up(a, "borough").iloc[0]
    assert r.population == 500 and r.minutes == 19 and r.pct_close == 50  # empty tract ignored; no route counts in the share only


def test_table_is_complete(travel, tracts):
    combos = len(TYPE_SECTOR) + 3 * len(SCHOOLS)
    assert len(travel) == combos * len(tracts) and not travel.duplicated(["geoid", "type", "run_by"]).any()
    assert travel[["walk", "transit", "walk_close", "transit_close"]].notna().all().all()


def test_transit_is_never_slower_than_walking(travel):
    assert (travel.transit <= travel.walk + .05).all()


def test_walking_is_never_shorter_than_a_straight_line(homes, places, tracts):
    lived = homes.geoid.map(tracts.set_index("geoid").population).to_numpy() > 0
    for k in ("Hospitals", "Subway stations", "Pharmacies"):
        p = places[places["type"] == k]
        straight = cKDTree(p[["x", "y"]]).query(homes[["x", "y"]])[0] / walk.FT_PER_MINUTE
        assert (homes[k] >= straight - .6)[lived].all()  # street points are rounded and up to 100 ft apart
        assert 1.1 < np.median(homes[k][lived] / np.maximum(straight[lived], .5)) < 1.6


def test_matches_a_separate_calculation(net, homes, places):
    """The build uses its own search; SciPy's must give the same times."""
    p = places[places["type"] == "Libraries"]
    for i in range(7, len(homes), 3000):
        assert net.minutes_to(homes.x[i], homes.y[i], net.snap(p.x, p.y)).min() == pytest.approx(homes["Libraries"][i], abs=.15)


def test_water_is_not_walked_on(travel, tracts, net, places):
    si = tracts[(tracts.borough == "Staten Island") & (tracts.population > 0)].geoid
    assert np.isinf(travel[(travel["type"] == "Bike share") & travel.geoid.isin(si)].walk).all()
    # Roosevelt Island to the Upper East Side hospitals: half a mile of river, but a long way round by Queens
    hospitals = places[places["type"] == "Hospitals"]
    x, y = 997300, 216600
    straight = np.hypot(hospitals.x - x, hospitals.y - y).min() / FT_PER_MILE
    assert straight < .6 and net.minutes_to(x, y, net.snap(hospitals.x, hospitals.y)).min() > 25


def test_subsets_are_never_closer(homes):
    assert (homes["Step-free subway stations"] >= homes["Subway stations"] - .1).all()
    assert (homes["Frequent bus stops"] >= homes["Bus stops"] - .1).all()


def test_city_line_is_not_a_wall(tracts, travel):
    """Rosedale's nearest hospital is across the line in Nassau, not 4 miles away inside Queens."""
    a = reach(tracts, travel, "Hospitals")
    assert set(a[a.neighborhood == "Rosedale"].nearest) == {"Long Island Jewish Valley Stream"}


# ---------- Transit ----------
def test_ride_follows_the_timetable():
    """Two stops on a line, then a change: wait, ride, change and walk must add up."""
    travel = pytest.importorskip("travel")
    inf = np.inf
    # line 0: stop 0 at 10:05 -> stop 1 at 10:15; line 1: stop 2 leaves at 10:16 (too early) and 10:20 -> stop 3
    dep, arr = np.array([605., 616, 620]), np.array([615., 626, 630])
    a, b, trip = (np.array(v, "int32") for v in ([0, 2, 2], [1, 3, 3], [0, 1, 2]))
    ptr, to, minutes = np.array([0, 0, 1, 1, 1]), np.array([2], "int32"), np.array([2.])
    go = lambda direct, start=600.: travel.ride(dep, arr, a, b, trip, 3, np.ones(4), ptr, to, minutes, np.array([[3., inf, inf, inf]]),
                                                np.array([start]), 150., np.array([[inf, inf, inf, 4.]]), np.array([[direct]]))
    m, stop = go(inf)
    assert m[0, 0] == 34 and stop[0, 0] == 3  # 10:30 + 4 minutes on foot
    assert go(20.)[0][0, 0] == 20 and go(20.)[1][0, 0] == -1  # walking wins
    assert np.isinf(go(inf, 602.)[0][0, 0])  # reaches the stop at 10:05 with no minute to spare


@pytest.mark.parametrize("a, b, lo, hi", [
    ("Flushing-Main St", "Times Sq-42 St", 36, 48), ("Coney Island-Stillwell Av", "Times Sq-42 St", 48, 64),
    ("Canarsie-Rockaway Pkwy", "14 St-Union Sq", 34, 46), ("Wakefield-241 St", "Times Sq-42 St", 52, 70), ("St George", "South Ferry", 30, 50)])
def test_known_trips(a, b, lo, hi, timetable):
    travel, stops, moves, names, changes = timetable
    subway = stops.stop_id.str.startswith("subway ").to_numpy()
    at = lambda n: np.where(stops.stop_id.map(names).eq(n), 0., np.inf)[None]
    m, _ = travel.ride(*(moves[c].to_numpy(t) for c, t in (("dep", float), ("arr", float), ("a", "int32"), ("b", "int32"), ("trip", "int32"))),
                       int(moves.trip.max()) + 1, np.where(subway, 2., 1.), *changes, at(a), np.array(travel.STARTS, float), 150., at(b), np.array([[np.inf]]))
    assert lo < m[0, 0] < hi


@pytest.fixture(scope="session")
def timetable():
    travel = pytest.importorskip("travel")
    from gtfs import read
    stops, moves = travel.timetable(travel.service_day())
    s = read("gtfs_subway", "stops")
    return travel, stops, moves, dict(zip("subway " + s.stop_id, s.stop_name)), travel.changes(stops)


# ---------- What if ----------
def test_effect_counts_people():
    t = pd.DataFrame({"geoid": ["a", "b"], "neighborhood": "N", "borough": "B", "population": [500, 1000]})
    k = STARTS_PER_TRACT
    before = np.r_[np.full(k, 15.), np.full(k, np.inf)]
    new = np.r_[[5.] * (k - 1), 30., np.full(k, 25.)]
    d, total = whatif.effect(t, before, new)
    assert total["close"] == 400 and total["shorter"] == 1400 and total["saved"] == pytest.approx(10)
    assert d.before.tolist() == [15, np.inf] and d["first"].tolist() == [False, True]


def test_best_spot_matches_its_effect(tracts, homes):
    """The ranking and the detailed result are worked out separately and must agree."""
    b = walk.between()
    top = whatif.best(tracts, homes["Hospitals"], b)
    assert top.close.is_monotonic_decreasing and len(top) == 10 and top.close.iloc[0] > 10_000
    for g, close in zip(top.geoid[:3], top.close):
        new = b[np.flatnonzero(tracts.geoid == g)[0]]
        assert whatif.effect(tracts, homes["Hospitals"], np.where(new == 255, np.inf, new / 2))[1]["close"] == pytest.approx(close, abs=1)


def test_a_place_that_exists_helps_nobody_more(tracts, homes, net, places):
    p = places[(places["type"] == "Hospitals") & places.in_city].iloc[0]
    new = net.minutes_to(p.x, p.y, net.snap(homes.x, homes.y))
    assert whatif.effect(tracts, homes["Hospitals"], new)[1]["close"] < 50
