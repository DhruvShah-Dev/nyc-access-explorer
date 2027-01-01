"""Priority score: high only where a place type is BOTH slow to reach and needed.

far  = how the tract's travel time ranks among all tracts (0-100)
need = average rank of the need measures chosen for that type in config.NEED (0-100)
priority = square root of far x need, so a high value in one cannot hide a low value in the other
"""
import numpy as np
import pandas as pd

from config import NEED

MIN_PEOPLE = 5000  # smallest neighborhood that is ranked
TOP = 10


def rank(s):
    return 100 * s.rank(pct=True)


def score(access, kind, measures=None, far_weight=.5):
    """access: tracts with `minutes` and the area measures. Only lived-in tracts are scored."""
    a = access[(access.population >= 100) & access.minutes.notna()].copy()
    a["far"] = rank(a.minutes)
    a["need"] = pd.concat([rank(a[m]) for m in (measures or NEED[kind])], axis=1).mean(axis=1)
    a = a[a.need.notna()]
    a["priority"] = a.far ** far_weight * a.need ** (1 - far_weight)
    return a


def neighborhoods(scored):
    s = scored
    cols = ["priority", "far", "need", "minutes"]
    g = s[cols].mul(s.population, axis=0).assign(population=s.population).groupby([s.neighborhood, s.borough]).sum()
    g[cols] = g[cols].div(g.population, axis=0)
    g = g[g.population >= MIN_PEOPLE].reset_index()
    return g.sort_values("priority", ascending=False, ignore_index=True)


def versions(kind):
    """Other reasonable ways to compute the score: shift the weights, or drop one need measure."""
    m = NEED[kind]
    out = [(m, w) for w in (.35, .5, .65)]
    if len(m) > 1:
        out += [([x for x in m if x != drop], .5) for drop in m]
    return out


def ranked(access, kind):
    """Neighborhoods by priority, with `steady`: % of versions in which each stays in the top 10."""
    main = neighborhoods(score(access, kind))
    hits = pd.Series(0, index=main.neighborhood + main.borough)
    v = versions(kind)
    for measures, w in v:
        top = neighborhoods(score(access, kind, measures, w)).head(TOP)
        hits[top.neighborhood + top.borough] += 1
    main["steady"] = 100 * hits.to_numpy() / len(v)
    return main


def by_income(access):
    """Average travel time for four equal groups of residents, from lowest to highest income tract."""
    a = access[(access.population > 0) & access.income.notna() & np.isfinite(access.minutes)].sort_values("income")
    share = (a.population.cumsum() - a.population / 2) / a.population.sum()
    group = np.minimum((share * 4).astype(int), 3)
    g = a.assign(pm=a.minutes * a.population).groupby(group)
    return pd.DataFrame({"group": ["Lowest income", "Lower middle", "Upper middle", "Highest income"],
                         "minutes": (g.pm.sum() / g.population.sum()).to_numpy()})
