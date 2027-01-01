import json

import numpy as np
import pandas as pd
import pytest

import need
import people
import walk
from access import reach
from config import EXTRA_LABELS, MEASURES, NEED, RAW, TYPE_SECTOR


@pytest.fixture(scope="module")
def access(tracts):
    return reach(tracts, walk.table(), "Primary care clinics")


def test_every_type_has_need_measures(tracts):
    assert set(NEED) == set(TYPE_SECTOR)
    for m in {m for v in NEED.values() for m in v}:
        assert m in tracts and (m in MEASURES or m in EXTRA_LABELS)


def test_city_totals_match_known_facts(tracts):
    """Published Census figures for New York City, with room for rounding."""
    c = people.summarize(tracts.assign(all=1), "all").iloc[0]
    for k, lo, hi in [("population", 8.2e6, 8.9e6), ("poverty", 16, 20), ("no_car", 52, 58), ("over65", 15, 18),
                      ("under18", 19, 22), ("income", 78e3, 85e3), ("rent", 1700, 2000), ("food_stamps", 18, 24)]:
        assert lo <= c[k] <= hi, (k, c[k])


def test_percentages_are_valid(tracts):
    for k, v in MEASURES.items():
        if "%" in v[2]:
            assert tracts[k].dropna().between(0, 100).all(), k


def test_incidents_are_all_counted(tracts):
    raw = pd.DataFrame(json.loads((RAW / "crashes.json").read_text()))
    ok = pd.to_numeric(raw.latitude).between(40.4, 41).sum()
    assert .97 * ok < tracts.crashes.sum() <= ok


def test_rollup_sums(tracts):
    b = people.summarize(tracts, "borough")
    assert b.population.sum() == tracts.population.sum() and b.felonies.sum() == tracts.felonies.sum()


def test_score_needs_both(access):
    s = need.score(access, "Primary care clinics")
    assert s.priority.between(0, 100).all()
    assert (s.priority <= np.maximum(s.far, s.need) + 1e-9).all() and (s.priority >= np.minimum(s.far, s.need) - 1e-9).all()
    near = s[s.far < 5]
    assert near.priority.max() < 25  # a clinic next door is never high priority


def test_ranking(access):
    r = need.ranked(access, "Primary care clinics")
    assert r.priority.is_monotonic_decreasing and r.population.min() >= need.MIN_PEOPLE
    assert r.steady.between(0, 100).all() and r.steady.iloc[0] >= 50 and r.steady.iloc[-1] == 0


def test_income_groups(access):
    g = need.by_income(access)
    assert len(g) == 4 and g.minutes.between(1, 60).all()
