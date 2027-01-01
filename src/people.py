"""Facts about each census tract: people, money, health, safety and housing."""
import json

import geopandas as gpd
import numpy as np
import pandas as pd

import crime
from config import BRACKETS, CDC_NAMES, CRS_FT, FT_PER_MILE, MEASURES, RAW

INCIDENTS = ["crashes", "felonies", "violent", "evictions", "heat", "rodent", "noise"]


def acs(name):
    d = pd.read_csv(RAW / f"acs_{name}.dat", sep="|", dtype=str)
    d.index = d.GEO_ID.str[-11:]
    v = d.filter(like="_E").apply(pd.to_numeric, errors="coerce")
    v.columns = v.columns.str[-3:].astype(int)
    return v.where(v >= 0)  # Census writes large negative numbers for "not available"


def pct(part, whole):
    return 100 * part / whole.where(whole > 0)


def census():
    pop, kids, car = acs("B01003")[1], acs("B09001"), acs("B08201")
    pov, edu, eng = acs("C17002"), acs("B15003"), acs("C16002")
    snap, web = acs("B22010"), acs("B28002")
    counts = {f"{k}_{i}": acs(table)[first + i].fillna(0) for k, (table, first, edges, _) in BRACKETS.items()
              for i in range(len(edges))}
    return pd.DataFrame({
        **counts, "population": pop, "households": car[1],
        "under18": pct(kids[1], pop), "over65": pct(acs("B09020")[1], pop),
        "under5": pct(kids[3] + kids[4], pop), "age5_11": pct(kids[5] + kids[6] + kids[7], pop),
        "age9_14": pct(kids[7] + kids[8], pop), "age12_17": pct(kids[8] + kids[9], pop),
        "limited_english": pct(eng[[4, 7, 10, 13]].sum(axis=1), eng[1]),
        "income": acs("B19013")[1], "rent": acs("B25064")[1],
        "poverty": pct(pov[2] + pov[3], pov[1]), "food_stamps": pct(snap[2], snap[1]),
        "no_degree": 100 - pct(edu[[22, 23, 24, 25]].sum(axis=1), edu[1]),
        "no_car": pct(car[2], car[1]), "no_internet": pct(web[13], web[1])})


def health():
    d = pd.DataFrame(json.loads((RAW / "places_cdc.json").read_text(encoding="utf-8")))
    d["data_value"] = pd.to_numeric(d.data_value)
    h = d.pivot(index="locationname", columns="measureid", values="data_value")
    h["DENTAL"] = 100 - h.DENTAL
    return h[list(CDC_NAMES)].rename(columns=CDC_NAMES)


def incidents(tracts):
    """Count events in each tract. Events at 0,0 or outside the city are dropped."""
    out = {}
    for key, file in zip([k for k in INCIDENTS if k not in ("felonies", "violent")],
                         ["crashes", "evictions", "311_heat", "311_rodent", "311_noise"]):
        d = pd.DataFrame(json.loads((RAW / f"{file}.json").read_text(encoding="utf-8")))
        d = d.assign(lat=pd.to_numeric(d.latitude), lon=pd.to_numeric(d.longitude),
                     n=pd.to_numeric(d.n) if "n" in d else 1)
        d = d[d.lat.between(40.4, 41) & d.lon.between(-74.4, -73.6)]
        g = gpd.GeoDataFrame(d[["n"]], geometry=gpd.points_from_xy(d.lon, d.lat), crs=4326).to_crs(CRS_FT)
        # Streets are often tract borders, so a point can fall a few feet off; use the nearest within 100 ft.
        j = gpd.sjoin_nearest(g, tracts[["geoid", "geometry"]], max_distance=100)
        out[key] = j[~j.index.duplicated()].groupby("geoid").n.sum()
    return pd.DataFrame(out).join(crime.per_tract(crime.build(tracts)), how="outer")


def rates(t):
    """Rates from counts. Works on tracts and on groups of tracts alike."""
    enough = t.population.where(t.population >= 500)
    homes = t.households.where(t.households >= 200)
    return t.assign(density=t.population / t.sq_miles, crash_rate=t.crashes / t.sq_miles,
                    felony_rate=1000 * t.felonies / enough, violent_rate=1000 * t.violent / enough, eviction_rate=1000 * t.evictions / homes,
                    heat_rate=1000 * t.heat / enough, rodent_rate=1000 * t.rodent / enough,
                    noise_rate=1000 * t.noise / enough)


def add_measures(tracts):
    t = tracts.merge(census(), left_on="geoid", right_index=True, how="left")
    t = t.merge(health(), left_on="geoid", right_index=True, how="left")
    t = t.merge(incidents(tracts), left_on="geoid", right_index=True, how="left")
    fill = ["population", "households", *INCIDENTS]
    t[fill] = t[fill].fillna(0).astype(int)
    t["sq_miles"] = t.area / FT_PER_MILE ** 2
    return rates(t)


def bracket_median(d, key):
    """Median of a combined area, read off its bracket counts. NaN when it falls in the open top bracket."""
    _, _, edges, unit = BRACKETS[key]
    n = d[[f"{key}_{i}" for i in range(len(edges))]].to_numpy(float)
    total, below, out = n.sum(axis=1), np.cumsum(n, axis=1), np.full(len(d), np.nan)
    for r in range(len(d)):
        if total[r]:
            i = int(np.searchsorted(below[r], total[r] / 2))
            if i < len(edges) - 1:
                start = below[r, i] - n[r, i]
                out[r] = unit * (edges[i] + (edges[i + 1] - edges[i]) * (total[r] / 2 - start) / n[r, i])
    return pd.Series(out, index=d.index)


def summarize(t, by):
    """Roll tracts up to neighborhoods, boroughs or the city: counts are summed, rates are weighted averages."""
    g = t.groupby(by)
    brackets = [f"{k}_{i}" for k, b in BRACKETS.items() for i in range(len(b[2]))]
    out = g[["population", "households", "sq_miles", *INCIDENTS, *brackets]].sum()
    for k, (_, _, _, weight) in MEASURES.items():
        if weight:
            w = t[weight].where(t[k].notna())
            keys = [t[c] for c in ([by] if isinstance(by, str) else by)]
            out[k] = (t[k] * w).groupby(keys).sum(min_count=1) / w.groupby(keys).sum().replace(0, np.nan)
    for k in BRACKETS:  # average of tract medians only where the true median is above the top bracket
        out[k] = bracket_median(out, k).fillna(out[k])
    return rates(out.drop(columns=brackets)).reset_index()
