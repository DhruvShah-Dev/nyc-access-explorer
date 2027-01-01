"""How long it takes each tract to reach the nearest place of one type, and roll-ups to neighborhood and borough."""
import numpy as np
import pandas as pd

from config import TRAVEL


def reach(tracts, travel, kind, run_by="All", mode="Walk"):
    """Tracts plus: minutes to the nearest place (on foot, or by subway and bus), its name, time band."""
    m = TRAVEL[mode]
    d = travel[(travel["type"] == kind) & (travel.run_by == run_by)].set_index("geoid")
    t = tracts.copy()
    t["minutes"] = t.geoid.map(d[m["column"]]).astype(float)  # infinite: no way there on foot
    t["close"] = t.geoid.map(d[m["column"] + "_close"]).astype(float)  # share of its addresses
    t["nearest"] = t.geoid.map(d[m["column"] + "_to"]).where(np.isfinite(t.minutes), "")
    t["band"] = pd.cut(t.minutes.clip(upper=1e6), [-1, *m["edges"], np.inf], labels=m["labels"], right=False)
    return t


def roll_up(access, by):
    """Population-weighted averages: what a typical resident of the area faces."""
    a = access[(access.population > 0) & access.minutes.notna()]
    some = np.isfinite(a.minutes)  # the average covers those who can get there; the share covers everyone
    g = a.assign(pm=a.minutes.where(some, 0) * a.population, can=a.population.where(some, 0), near=a.population * a.close).groupby(by)
    out = g.agg(population=("population", "sum"), pm=("pm", "sum"), can=("can", "sum"), near=("near", "sum")).reset_index()
    out["minutes"] = out.pm / out.can.replace(0, np.nan)
    out["pct_close"] = 100 * out.near / out.population
    return out.drop(columns=["pm", "can", "near"])
