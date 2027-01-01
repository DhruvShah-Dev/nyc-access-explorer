"""What changes if one new place opens. Times are on foot, from a few addresses in every census tract."""
import numpy as np

from config import STARTS_PER_TRACT, TRAVEL
from need import MIN_PEOPLE

CLOSE = TRAVEL["Walk"]["good"]


def effect(tracts, before, new):
    """Tracts with the average walk before and after, and city totals. before, new: minutes from every starting address."""
    b, n = (np.asarray(v, float).reshape(-1, STARTS_PER_TRACT) for v in (before, new))
    a = np.minimum(b, n)
    first = np.isinf(b) & np.isfinite(a)  # could not get there on foot at all
    saved = np.where(np.isfinite(b), np.where(np.isfinite(b), b, 0) - np.where(np.isfinite(b), a, 0), 0)
    t = tracts[["geoid", "neighborhood", "borough", "population"]].assign(
        before=b.mean(1), after=a.mean(1), saved=saved.mean(1), first=first.any(1))
    each = tracts.population.to_numpy()[:, None] / STARTS_PER_TRACT * np.ones_like(b)  # residents per address
    less = saved >= 1
    return t, {"close": int(round(each[(b > CLOSE) & (a <= CLOSE)].sum())), "shorter": int(round(each[less | first].sum())),
               "saved": float((saved * each)[less].sum() / max(each[less].sum(), 1))}


def best(tracts, before, between, borough=None, n=10):
    """Areas where one new place would bring the most residents within a 10-minute walk, at most one per neighborhood."""
    b = np.asarray(before, float)
    people = np.repeat(tracts.population.to_numpy(float), STARTS_PER_TRACT) / STARTS_PER_TRACT
    close = (between <= 2 * CLOSE) @ (people * (b > CLOSE))
    d = tracts[["geoid", "neighborhood", "borough", "population"]].assign(close=close.round().astype(int))
    d = d[(d.population >= 100) & (d.groupby(["neighborhood", "borough"]).population.transform("sum") >= MIN_PEOPLE)]
    if borough:
        d = d[d.borough == borough]
    return d.sort_values(["close", "population"], ascending=False).drop_duplicates(["neighborhood", "borough"]).head(n).reset_index(drop=True)
