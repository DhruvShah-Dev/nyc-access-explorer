"""Print the headline findings from the built data. Run after build.py."""
import geopandas as gpd
import pandas as pd

import need
import walk
from access import reach, roll_up
from config import NEED, OUT, STARTS_PER_TRACT, TYPE_SECTOR


def main():
    tracts = gpd.read_parquet(OUT / "tracts.parquet")
    travel = walk.table()
    tops, rows = [], []
    for kind in NEED:
        a = reach(tracts, travel, kind)
        r, g = need.ranked(a, kind), need.by_income(a).minutes
        tops.append(r.head(need.TOP).assign(type=kind))
        rows.append((kind, roll_up(a.assign(all=1), "all").pct_close[0], r.neighborhood[0], r.priority[0], r.steady[0], g[0], g[3]))
    d = pd.DataFrame(rows, columns=["type", "pct_10_min", "top", "score", "steady", "low_income_min", "high_income_min"])
    print(d.round(2).to_string(index=False))
    print(f"\nLowest-income areas are closer than highest-income areas for {(d.low_income_min < d.high_income_min).sum()} of {len(d)} types; farther for:",
          ", ".join(d.type[d.low_income_min > d.high_income_min]))
    t = pd.concat(tops)
    print("\nMost often in a top 10, out of", len(NEED), "place types")
    print(t.groupby(["neighborhood", "borough"]).agg(times=("type", "size"), sectors=("type", lambda s: s.map(TYPE_SECTOR).nunique()),
                                                    population=("population", "first")).sort_values("times", ascending=False).head(10).to_string())
    h = walk.homes()  # a few addresses per tract, each standing for an equal share of its residents
    h["borough"] = h.geoid.map(tracts.set_index("geoid").borough)
    h["people"] = h.geoid.map(tracts.set_index("geoid").population) / STARTS_PER_TRACT
    far_both = (h["Subway stations"] > 20) & (h["Frequent bus stops"] > 5)
    print(f"\nOver a 20-minute walk from a subway and over 5 minutes from a frequent bus: {h.people[far_both].sum():,.0f} residents")
    print(h[far_both].groupby("borough").people.sum().round().to_string())
    ada = (h["Subway stations"] <= 10) & (h["Step-free subway stations"] > 10)
    print(f"Within a 10-minute walk of a subway but not of a step-free one: {h.people[ada].sum():,.0f} residents")


if __name__ == "__main__":
    main()
