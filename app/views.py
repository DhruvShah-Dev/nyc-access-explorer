"""The seven views. Each one draws its own controls, map and numbers."""
import html

import altair as alt
import common as c
import geopandas as gpd
import numpy as np
import pandas as pd
import streamlit as st
from scipy.spatial import cKDTree

import crime
import locate as geo
import need
import pins
import walk
import whatif
from access import roll_up
from config import (BOROUGHS, CRIME_TYPES, CRS_FT, EXTRA_LABELS, FT_PER_MILE, MAJOR, MEASURES, NEED, SCHOOLS, SECTORS, STARTS_PER_TRACT, TRAVEL, TYPE_SECTOR)
from people import summarize

APPROX = {"Dentists", "Optometrists", "Ophthalmologists", "Urgent care", "Trade & business schools"}
URGENT = {"Hospitals": "Not every hospital has an emergency room. In an emergency, call 911. ",
          "Mental health clinics": "In a crisis, call or text 988. "}
SECTOR_ICON = {"Healthcare": "local_hospital", "Transportation": "directions_subway", "Education": "school",
               "Food": "restaurant", "Safety": "local_police", "Community": "park"}
MIN_PEOPLE = need.MIN_PEOPLE
AWAY = {"Walk": " on foot", "Subway & bus": " by subway, bus or on foot"}
RIDE_NOTE = "Weekday, 10am to noon, including the walk and the wait. "


def label(measure):
    return EXTRA_LABELS.get(measure) or MEASURES[measure][1]


def show(measure, value):
    return "–" if pd.isna(value) else MEASURES[measure][2].format(value)


def travel_time(v, mode):
    return (v.map(c.minutes) + AWAY[mode]).where(np.isfinite(v), "Not reachable on foot")


def cut_off(access):
    """A note when residents of a whole borough cannot walk to any."""
    a = access[access.population > 0]
    share = np.isinf(a.minutes).groupby(a.borough).mean()
    return "".join(f"{b}: none reachable on foot. " for b in share.index[share > .9])


def pickers(ask_run_by=True):
    a = b = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    name = a.segmented_control("Sector", list(SECTORS), default="Healthcare", required=True, key="sector", label_visibility="collapsed",
                               format_func=lambda s: f":material/{SECTOR_ICON[s]}: {s}")
    borough = c.borough_picker(b)
    sector = SECTORS[name]
    t1 = t2 = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    kind = t1.pills("Type", sector["types"], default=sector["types"][0], required=True, key=f"type_{name}", label_visibility="collapsed")
    run_by = "All"
    if kind in SCHOOLS and ask_run_by:
        run_by = t2.segmented_control("Run by", ["All", "Public", "Charter", "Private"], default="All", required=True, key="run_by", label_visibility="collapsed")
    c.style(sector["ramp"])
    return sector, borough, kind, run_by


# ---------- Access ----------
def access_view():
    sector, borough, kind, run_by = pickers()
    left, right = st.columns([1.75, 1], gap="medium")
    with right:
        mode = c.travel_picker(kind)
        how = TRAVEL[mode]
        points, access = c.analyse(kind, run_by, mode)
        shown = points[points.in_city] if borough == c.CITY else points[points.borough == borough]
        area = access if borough == c.CITY else access[access.borough == borough]
        boro = roll_up(access, "borough").set_index("borough")
        hoods = roll_up(area, ["neighborhood", "borough"])
        hoods = hoods[(hoods.population >= MIN_PEOPLE) & hoods.minutes.notna()].sort_values("minutes", ascending=False).reset_index(drop=True)
        total = roll_up(area.assign(all=1), "all").iloc[0]
        c.answer(f"Average {'walk' if mode == 'Walk' else 'trip'} to {kind if kind == 'Pre-K' else kind.lower()}", c.minutes(total.minutes), [
            (f"Residents within {how['good']} min", f"{total.pct_close:.0f}%", None), (kind, f"{len(shown):,}", None)])
        c.caption("Farthest neighborhoods")
        focus = c.hood_table(hoods, "minutes", "Minutes", "%.0f", borough, f"far_{kind}_{run_by}_{borough}_{mode}", height=248, color=sector["ramp"][3])
        c.caption(f"Within {how['good']} minutes, and average trip")
        c.bars([(b, boro.pct_close[b] / 100, f"{boro.pct_close[b]:.0f}%", c.minutes(boro.minutes[b]))
                for b in BOROUGHS], on=borough)
    with left:
        c.legend(sector["ramp"], how["labels"], kind)
        lived = access.population > 0
        t = access[["geoid", "borough"]].assign(
            band=access.band.cat.codes.where(lived), a=access.neighborhood,
            b=np.where(lived, travel_time(access.minutes, mode), "No residents"),
            c=access.nearest.where(lived, ""))
        t.attrs["ramp"] = sector["ramp"]
        c.draw([c.tract_layer(t, borough), *c.places_layers(shown, kind, grow=1.8 if focus else 1.3 if borough != c.CITY else 1)],
               borough, focus, f"map_{kind}", shading=True)
        note = "Approximate list: some offices may have moved or closed. " if kind in APPROX else ""
        ride = RIDE_NOTE if mode != "Walk" else cut_off(access)
        st.caption(f"{URGENT.get(kind, '')}{ride}{note}Source: {', '.join(points.source.unique())}")


# ---------- Need ----------
@st.cache_data(max_entries=80)
def need_results(kind, run_by, mode):
    _, access = c.analyse(kind, run_by, mode)
    return need.score(access, kind), need.ranked(access, kind), need.by_income(access)


def need_view():
    sector, borough, kind, run_by = pickers()
    left, right = st.columns([1.75, 1], gap="medium")
    with right:
        mode = c.travel_picker(kind)
        points, access = c.analyse(kind, run_by, mode)
        scored, hoods, income = need_results(kind, run_by, mode)
        if borough != c.CITY:
            hoods = hoods[hoods.borough == borough].reset_index(drop=True)
        c.caption("Highest priority: far away and most needed")
        hoods = hoods.assign(minutes=hoods.minutes.replace(np.inf, np.nan))
        focus = c.hood_table(hoods, "priority", "Score", "%.0f", borough, f"need_{kind}_{run_by}_{borough}_{mode}", color=sector["ramp"][3], extra={
            "minutes": st.column_config.NumberColumn("Min", format="%.0f", width=42),
            "steady": st.column_config.ProgressColumn("Steady", format="%.0f%%", min_value=0, max_value=100, width=66,
                                                      help="How often it stays in the city's top 10 when the score is calculated in other reasonable ways.")})
        st.caption("Need here: " + ", ".join(label(m).lower() for m in NEED[kind]))
        c.caption("Average trip by neighborhood income")
        top = income.minutes.max()
        c.bars([(g, v / top, f"{v:.1f} min") for g, v in zip(income.group, income.minutes)])
    with left:
        labels = ["Under 30", "30–44", "45–59", "60–74", "75 and over"]
        c.legend(sector["ramp"], labels, kind, "Not scored")
        t = access[["geoid", "borough", "neighborhood", "minutes"]].merge(
            scored[["geoid", "priority", "far", "need"]], on="geoid", how="left")
        t["band"] = pd.cut(t.priority, [-1, 30, 45, 60, 75, 101], labels=False, right=False)
        t["a"] = t.neighborhood
        t["b"] = np.where(t.priority.notna(), "Score " + t.priority.map("{:.0f}".format), "Not scored: few residents")
        t["c"] = np.where(t.priority.notna(), travel_time(t.minutes, mode) + " · need " + t.need.map("{:.0f}".format), "")
        t.attrs["ramp"] = sector["ramp"]
        shown = points[points.in_city] if borough == c.CITY else points[points.borough == borough]
        c.draw([c.tract_layer(t, borough), *c.places_layers(shown, kind, grow=1.8 if focus else 1)], borough, focus, f"need_map_{kind}", shading=True)


# ---------- Crime ----------
MAX_SPOTS = 3000  # more dots than this hide each other on a city map


@st.cache_data
def crimes():
    d = pd.read_parquet(crime.OUT / "crime.parquet")
    return d[d.kind != "Other felony"]


@st.cache_data(max_entries=40)
def crime_tables(kind):
    """Reports of one kind: every row, then latest and previous year by neighborhood and by tract."""
    d = crime.pick(crimes(), kind)
    t = c.load()["tracts"]
    people = t.groupby(["neighborhood", "borough"], as_index=False).population.sum()
    h = d.groupby(["neighborhood", "borough", "recent"], observed=True).size().unstack(fill_value=0).reindex(columns=[True, False], fill_value=0)
    h.columns = ["reports", "before"]
    h = people.merge(h.reset_index().astype({"neighborhood": str, "borough": str}), how="left").fillna({"reports": 0, "before": 0})
    h["rate"] = 1000 * h.reports / h.population.where(h.population >= MIN_PEOPLE)
    h["change"] = 100 * (h.reports / h.before.where(h.before >= 30) - 1)  # percentages of tiny numbers mislead
    n = d[d.recent].groupby("geoid", observed=True).size()
    return d, h, t.geoid.map(n.rename(index=str)).fillna(0).astype(int)


def count_bands(v):
    """None, then four roughly equal groups of the areas that have any."""
    some = v[v > 0]
    cuts = np.unique(np.ceil(some.quantile([.25, .5, .75]))) + 1 if len(some) else np.array([2.])
    cuts = cuts[cuts <= some.max()] if len(some) else cuts
    edges = [0, 1, *cuts]
    names = ["None"] + [f"{a:,.0f}" if b - a == 1 else f"{a:,.0f}–{b - 1:,.0f}" for a, b in zip(edges[1:], edges[2:])] + [f"{edges[-1]:,.0f}+"]
    return pd.cut(v, [*edges, np.inf], labels=False, right=False), names


def digits(v):
    """Decimals that keep small rates readable."""
    top = v.max()
    return 0 if top >= 1000 else 1 if top >= 10 else 2


def rate_bands(v):
    """Five equal groups; where many areas have none, they get their own color."""
    f = f"{{:,.{digits(v)}f}}".format
    zero = (v == 0).mean() > .1
    cuts = np.unique((v[v > 0] if zero else v).quantile([.25, .5, .75] if zero else [.2, .4, .6, .8]).round(digits(v)))
    cuts = cuts[cuts > 0]
    names = [f"Under {f(cuts[0])}", *[f"{f(x)}–{f(y)}" for x, y in zip(cuts, cuts[1:])], f"{f(cuts[-1])}+"]
    edges = [-np.inf, *cuts, np.inf]
    if zero:
        names, edges = ["None", *names], [-np.inf, 1e-9, *cuts, np.inf]
    return pd.cut(v, edges, labels=False, right=False), names


def spot_table(d):
    """Reports added up per location, or None when there are too many to draw."""
    if len(d) > MAX_SPOTS and len(d[["lat", "lon"]].drop_duplicates()) > MAX_SPOTS:
        return None
    k = d.assign(kind=d.kind.astype(str)).groupby(["lat", "lon", "kind"]).size().rename("n").reset_index().sort_values("n", ascending=False)
    k["b"] = k.kind + " " + k.n.astype(str)
    g = k.groupby(["lat", "lon"]).agg(n=("n", "sum"), b=("b", ", ".join)).reset_index()
    return g.assign(a=[f"{x:,} report{'s' if x > 1 else ''}" for x in g.n], c="")


def by_month(d, ink):
    m = d.groupby(["month", "recent"]).size().rename("n").reset_index()
    m["at"] = m.month.where(m.recent, m.month + pd.DateOffset(years=1))
    m["Year"] = np.where(m.recent, "Latest 12 months", "Year before")
    m["Month"] = m.month.dt.strftime("%b %Y")
    color = alt.Color("Year:N", scale=alt.Scale(domain=["Latest 12 months", "Year before"], range=[ink, "#a9afb8"]),
                      legend=alt.Legend(orient="top", title=None))
    base = alt.Chart(m).encode(
        x=alt.X("at:T", title=None, axis=alt.Axis(format="%b", grid=False, tickCount="month", labelColor="#666")),
        y=alt.Y("n:Q", title=None, axis=alt.Axis(gridColor="#eee", domain=False, ticks=False, tickCount=4, labelColor="#666")),
        color=color, tooltip=["Month", alt.Tooltip("n:Q", title="Reports", format=",")])
    return base.mark_line(strokeWidth=2) + base.mark_circle(size=60)


def by_hour(d, ink):
    h = d[d.recent].groupby("hour").size().reindex(range(24), fill_value=0).rename("n").reset_index()
    clock = lambda x: f"{x % 12 or 12} {'am' if x < 12 else 'pm'}"
    h["Hour"] = h.hour.map(clock)
    return alt.Chart(h).mark_bar(color=ink, cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("hour:O", title=None, axis=alt.Axis(labelAngle=0, ticks=False, labelColor="#666", values=[0, 6, 12, 18, 23],
                labelExpr="datum.value == 0 ? '12 am' : datum.value == 12 ? '12 pm' : datum.value > 12 ? (datum.value - 12) + ' pm' : datum.value + ' am'")),
        y=alt.Y("n:Q", title=None, axis=alt.Axis(gridColor="#eee", domain=False, ticks=False, tickCount=4, labelColor="#666")),
        tooltip=["Hour", alt.Tooltip("n:Q", title="Reports", format=",")])


def crime_view():
    ramp = SECTORS["Safety"]["ramp"]
    c.style(ramp)
    a = b = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    per = a.segmented_control("Show", ["Reports", "Per 1,000 residents"], default="Reports", required=True, key="crime_per", label_visibility="collapsed")
    borough = c.borough_picker(b)
    kind = st.pills("Type", CRIME_TYPES, default=CRIME_TYPES[0], required=True, key="crime_type", label_visibility="collapsed")
    d, hoods, tract_n = crime_tables(kind)
    here = d if borough == c.CITY else d[d.borough == borough]
    people = c.load()["tracts"].groupby("borough").population.sum()
    total = people.sum() if borough == c.CITY else people[borough]
    now, before = int(here.recent.sum()), int((~here.recent).sum())
    rate = per != "Reports"
    first = "rate" if rate else "reports"
    table = hoods[hoods.population >= MIN_PEOPLE]
    if borough != c.CITY:
        table = table[table.borough == borough]
    table = table.sort_values([first, "population"], ascending=False).reset_index(drop=True)

    known = table.change.notna()
    table["change"] = table.change.map("{:+.0f}%".format).where(known, "–")

    left, right = st.columns([1.75, 1], gap="medium")
    with right:
        c.answer("Reports in the latest 12 months", f"{now:,}", [
            ("From year before", f"{100 * (now / before - 1):+.0f}%".replace("-", "−") if before >= 30 else "–", None),
            ("Per 1,000 residents", f"{1000 * now / total:,.1f}" if now >= total / 2000 else f"{1000 * now / total:.2f}", None)])
        c.caption("Most " + ("per resident" if rate else "reports"))
        focus = c.hood_table(table, first, "Rate" if rate else "Reports", f"%.{digits(table.rate)}f" if rate else "localized", borough, f"crime_{kind}_{per}_{borough}", {
            "change": st.column_config.TextColumn("Change", width=62, help="From the year before. Left out where fewer than 30 were reported.")}
            if known.mean() > .5 else None, height=248, color=ramp[3])
        c.caption("By borough")
        n = d[d.recent].groupby("borough", observed=True).size().reindex(BOROUGHS, fill_value=0)
        r = 1000 * n / people[BOROUGHS]
        v = r if rate else n
        c.bars([(x, v[x] / v.max(), f"{n[x]:,}", f"{r[x]:.1f}" if r.max() >= 1 else f"{r[x]:.2f}") for x in BOROUGHS], on=borough)
        st.caption("Reports, and rate per 1,000 residents")
    with left:
        t = c.load()["tracts"]
        t = t[["geoid", "borough", "neighborhood", "population"]].merge(hoods[["neighborhood", "borough", "rate"]], how="left")
        if rate:
            v = t.rate
            band, names = rate_bands(hoods.rate.dropna())
            t = t.merge(hoods.assign(band=band)[["neighborhood", "borough", "band"]], how="left")
            t["b"] = np.where(v.notna(), v.map(f"{{:,.{digits(hoods.rate)}f}} per 1,000 residents".format), "Few residents")
            t["c"] = "Whole neighborhood"
        else:
            t["band"], names = count_bands(tract_n)
            t["b"] = [f"{x:,} report{'s' if x != 1 else ''}" for x in tract_n]
            t["c"] = "In this census tract"
        t["a"] = t.neighborhood
        shades = [ramp[i] for i in ([0, 1, 2, 3, 4] if len(names) == 5 else np.linspace(0, 4, len(names)).round().astype(int))]
        t.attrs["ramp"] = shades
        c.legend(shades, names, grey="Few residents" if rate else None, can_hide=True)
        spots = here[here.recent & here.x.notna()]
        if focus:
            spots = spots[(spots.neighborhood == focus[0]) & (spots.borough == focus[1])]
        spots = spot_table(spots)
        layers = [c.tract_layer(t, borough)]
        if spots is not None and len(spots):
            layers.append(c.spots_layer(spots, ramp[4]))
        c.draw(layers, borough, focus, f"crime_map_{per}", shading=True)
        months = f"{d[d.recent].month.min():%B %Y} to {d[d.recent].month.max():%B %Y}"
        st.caption(("Tick a neighborhood to see each location. " if spots is None else "") + f"Source: NYPD, {months}. Reports, not convictions, and not a measure of how safe a place is. "
                   "Sex crimes are not mapped: police withhold their locations.")
    if focus:
        here = here[(here.neighborhood == focus[0]) & (here.borough == focus[1])]
    if len(here[here.recent]):
        a, b, e = st.columns(3, gap="large")
        title = focus[0] if focus else "New York City" if borough == c.CITY else borough
        with a:
            c.caption(f"By month · {title}")
            st.altair_chart(by_month(here, ramp[3]).properties(height=210), width="stretch")
        with b:
            c.caption(f"By hour · {title}")
            st.altair_chart(by_hour(here, ramp[3]).properties(height=210), width="stretch")
        with e:
            c.caption(f"Where · {title}")
            p = here[here.recent].place.astype(str).value_counts()
            missing = p.get("Not stated", 0) / p.sum()
            p = p.drop("Not stated", errors="ignore")
            if missing > .5:
                st.caption("Not stated in most of these reports.")
            else:
                c.bars([(k, x / p.max(), f"{100 * x / p.sum():.0f}%") for k, x in p.items()])


@st.cache_data(ttl=3600, max_entries=50)
def crime_nearby(x, y):
    """Reports within a quarter mile, and what the middle resident of the city has within a quarter mile."""
    d = crimes()
    d = d[d.recent & d.x.notna()]
    t = c.load()["tracts"]
    t = t[t.population > 0]
    out = []
    for k in ["Shootings", *MAJOR]:
        tree = cKDTree(d.loc[d.kind == k, ["x", "y"]].to_numpy())
        n = pd.Series(tree.query_ball_point(t[["x", "y"]].to_numpy(), FT_PER_MILE / 4, return_length=True), index=t.index).sort_values()
        share = t.population[n.index].cumsum() / t.population.sum()
        out.append((k, int(tree.query_ball_point([x, y], FT_PER_MILE / 4, return_length=True)), int(n[share >= .5].iloc[0])))
    return out


# ---------- Area data ----------
@st.cache_data
def summaries():
    t = c.load()["tracts"]
    return (summarize(t, ["neighborhood", "borough"]), summarize(t, "borough").set_index("borough"),
            summarize(t.assign(all=1), "all").iloc[0])


def area_view():
    c.style(c.SLATE["ramp"])
    a = b = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    groups = list(dict.fromkeys(v[0] for v in MEASURES.values()))
    group = a.segmented_control("Topic", groups, default=groups[0], required=True, key="topic", label_visibility="collapsed")
    borough = c.borough_picker(b)
    options = [k for k, v in MEASURES.items() if v[0] == group]
    m = st.pills("Measure", options, default=options[0], required=True, format_func=label, key=f"measure_{group}", label_visibility="collapsed")

    tracts = c.load()["tracts"]
    hoods, boro, city = summaries()
    hoods = hoods[(hoods.population >= MIN_PEOPLE) & hoods[m].notna()]
    if borough != c.CITY:
        hoods = hoods[hoods.borough == borough]
    hoods = hoods.sort_values(m, ascending=False).reset_index(drop=True)
    left, right = st.columns([1.75, 1], gap="medium")
    with right:
        here = borough != c.CITY
        high, low = boro[m].idxmax(), boro[m].idxmin()
        c.answer(f"{label(m)}, {borough if here else 'New York City'}", show(m, boro[m][borough] if here else city[m]),
                 [("New York City", show(m, city[m]), None)] if here else [(f"Highest: {high}", show(m, boro[m][high]), None), (f"Lowest: {low}", show(m, boro[m][low]), None)])
        c.caption("Highest to lowest")
        table = hoods.assign(value=hoods[m])
        f = "%.1f" if m == "eviction_rate" else "%.0f%%" if "%" in MEASURES[m][2] else "localized"
        table["value"] = table.value.round(1 if m == "eviction_rate" else 0)
        focus = c.hood_table(table, "value", "Dollars" if m in ("income", "rent") else "Value", f, borough, f"area_{m}_{borough}", color=c.SLATE["ramp"][3])
        c.caption("By borough")
        c.bars([(x, boro[m][x] / boro[m].max(), show(m, boro[m][x])) for x in BOROUGHS], on=borough)
    with left:
        v = tracts[m].where(tracts.population > 0)
        cuts = np.unique(v.quantile([.2, .4, .6, .8]))
        ramp = c.SLATE["ramp"][-len(cuts) - 1:]
        names = [f"Under {show(m, cuts[0])}", *[f"{show(m, x)}–{show(m, y)}" for x, y in zip(cuts, cuts[1:])], f"{show(m, cuts[-1])}+"]
        c.legend(ramp, names, grey="No data")
        t = tracts[["geoid", "borough"]].assign(
            band=pd.cut(v, [-np.inf, *cuts, np.inf], labels=False, right=False), a=tracts.neighborhood,
            b=[f"{label(m)}: {show(m, x)}" for x in v], c=[f"{p:,} residents" for p in tracts.population])
        t.attrs["ramp"] = ramp
        c.draw([c.tract_layer(t, borough, True)], borough, focus, f"area_map_{group}")
        src = {"Health": "CDC PLACES 2025 (modeled estimates)", "People": "Census ACS 2020–2024", "Money & home": "Census ACS 2020–2024",
               "Safety & housing": "NYPD, 311 and city marshals; last 12 months"}[group]
        st.caption(f"Source: {src}")


# ---------- What if ----------
@st.cache_resource
def between():
    return walk.between()


@st.cache_data(max_entries=60)
def best_spots(kind, borough):
    t = c.load()["tracts"]
    return whatif.best(t, c.load()["homes"][kind], between(), None if borough == c.CITY else borough)


def set_spot(key, kind):
    """A click on the map or a tick in the table becomes the new place's position."""
    found = st.session_state[key].selection
    if "objects" in found:
        area = [o for o in found.objects.get("tracts", []) if o]
        if area:
            st.session_state.spot = ("area", area[0]["properties"]["geoid"])
            st.session_state.picks = st.session_state.get("picks", 0) + 1  # a new table, without the old tick
            st.session_state.try_address = ""
    elif found.rows:
        b = st.session_state.borough
        st.session_state.spot = ("area", best_spots(kind, b).geoid[found.rows[0]])
        st.session_state.try_address = ""


def new_place(tracts, kind, borough):
    """(name, lat, lon, minutes from every starting address) of the chosen position, or of the best one when nothing is chosen."""
    how, what = st.session_state.get("spot") or (None, None)
    if how == "address":
        name, lat, lon = what
        p = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(CRS_FT).iloc[0]
        near = tracts.borough[np.hypot(tracts.x - p.x, tracts.y - p.y).idxmin()]
        if borough in (c.CITY, near):
            return name, lat, lon, c.walks_from(p.x, p.y)[2]
    spots = best_spots(kind, borough)
    if how != "area" or (borough != c.CITY and tracts.borough[tracts.geoid == what].iloc[0] != borough):
        what = spots.geoid[0]
    i = int(np.flatnonzero(tracts.geoid == what)[0])
    home = c.load()["homes"].iloc[i * STARTS_PER_TRACT]  # its most central address
    p = gpd.GeoSeries(gpd.points_from_xy([home.x], [home.y]), crs=CRS_FT).to_crs(4326).iloc[0]
    new = between()[i]
    return tracts.neighborhood[i], p.y, p.x, np.where(new == 255, np.inf, new / 2)


def set_address():
    st.session_state.no_match = False
    text = st.session_state.try_address.strip()
    if not text:
        return
    try:
        hit = find(text)
    except Exception:
        hit = None
    if hit and c.in_city(hit[1], hit[2]):
        st.session_state.spot = ("address", hit)
        st.session_state.picks = st.session_state.get("picks", 0) + 1
    else:
        st.session_state.no_match = True


def whatif_view():
    sector, borough, kind, _ = pickers(False)
    tracts = c.load()["tracts"]
    points, _ = c.analyse(kind)
    name, lat, lon, new = new_place(tracts, kind, borough)
    t, total = whatif.effect(tracts, c.load()["homes"][kind], new)
    left, right = st.columns([1.75, 1], gap="medium")
    with right:
        st.markdown(f'<div class="where"><em>One more in</em> {html.escape(name)}</div>', unsafe_allow_html=True)
        c.answer("Residents gaining a 10-minute walk", f"{total['close']:,}", [
            ("Get a shorter walk", f"{total['shorter']:,}", "Residents who would save at least a minute."),
            ("Time they save", c.minutes(total["saved"]) if total["shorter"] else "–", "Average, each way.")],
            help="Residents who are over 10 minutes away now and would be within 10.")
        c.caption("Best areas")
        spots = best_spots(kind, borough)
        table = f"spots_{kind}_{borough}_{st.session_state.get('picks', 0)}"
        st.dataframe(spots[["close", "neighborhood"] + (["borough"] if borough == c.CITY else [])], hide_index=True, height=318, width="stretch",
                     on_select=lambda: set_spot(table, kind), selection_mode="single-row", key=table, column_config={
                         "close": st.column_config.ProgressColumn("Residents", format="localized", min_value=0, max_value=int(spots.close.max()) or 1, color=sector["ramp"][3], width=120),
                         "neighborhood": st.column_config.TextColumn("Neighborhood", width=190), "borough": st.column_config.TextColumn("Borough", width=85)})
        st.text_input("Or try an address", key="try_address", on_change=set_address, placeholder="Or try an address", icon=":material/search:", label_visibility="collapsed")
        if st.session_state.get("no_match"):
            st.info("No match in New York City.")
    with left:
        ramp = ["#d5ecd9", "#9fd3a9", "#55ab68", "#1f7a3a"]
        c.legend(ramp, ["1–5 min saved", "5–10", "10–20", "Over 20"], kind, "No change", extra=f'<span class="pin">{pins.small(pins.HERE)}New place</span>')
        t["band"] = pd.cut(t.saved.where(~t["first"], 99).where(t.population > 0), [1, 5, 10, 20, np.inf], labels=False, right=False)
        t["a"] = t.neighborhood
        t["b"] = ["Not reachable on foot" if b == np.inf else f"{c.minutes(a) if a < np.inf else 'Not reachable'} → {c.minutes(b)}" if s >= 1 or a == np.inf
                  else f"{c.minutes(a)} on foot, no change" for a, b, s in zip(t.before, t.after, t.saved)]
        t["c"] = [f"{p:,} residents" for p in t.population]
        t.attrs["ramp"] = ramp
        here = pd.DataFrame([dict(lat=lat, lon=lon, name="New place", detail=kind, address=name, type=pins.HERE)])
        area = f"whatif_map_{kind}"
        c.draw([c.tract_layer(t, c.CITY, True), *c.places_layers(points, kind, grow=1.3), *c.places_layers(here, None, "new", always=True)],
               key=area, at=(lat, lon, 12.9), on_select=lambda: set_spot(area, kind), card=False)
        st.caption("Click any area to try it there. Assumes everyone uses the nearest one, on foot.")


# ---------- Neighborhood ----------
@st.cache_data
def walks():
    """Average minutes on foot to every place type, per neighborhood and for the city."""
    out = {}
    for k in TYPE_SECTOR:
        a = c.analyse(k)[1]
        out[k] = (roll_up(a, ["neighborhood", "borough"]).set_index(["neighborhood", "borough"]).minutes, roll_up(a.assign(all=1), "all").minutes.iloc[0])
    return out


def compared(here, other=None):
    """Minutes on foot to every kind of place, here and there (another neighborhood, or the city), biggest gap first."""
    d = pd.DataFrame([(k, v.get(here), v.get(other) if other else base) for k, (v, base) in walks().items()], columns=["type", "here", "there"])
    return d.assign(more=d.here - d.there).sort_values("more", ascending=False, ignore_index=True)


def gaps(d, name, title):
    """Two dots on a line for each kind of place."""
    at = lambda v: min(v, 60) / 60 * 100
    rows = ""
    for r in d.itertuples():
        if pd.isna(r.here) or pd.isna(r.there):
            a = "not reachable on foot" if pd.isna(r.here) else c.minutes(r.here)
            rows += f'<div class="gap">{pins.small(r.type)}<div>{r.type}</div><small>{a}</small><b></b></div>'
            continue
        x, y = at(r.here), at(r.there)
        n = round(r.more)
        rows += (f'<div class="gap" title="{html.escape(name)} {c.minutes(r.here)}, {html.escape(title)} {c.minutes(r.there)}">{pins.small(r.type)}<div>{r.type}</div>'
                 f'<s><u style="left:{min(x, y):.1f}%;width:{abs(x - y):.1f}%"></u><i class="o" style="left:{y:.1f}%"></i><i style="left:{x:.1f}%"></i></s>'
                 f'<span>{r.here:.0f}</span><b class="{"far" if n > 0 else ""}">{f"{n:+d}".replace("-", "−") if n else "same"}</b></div>')
    st.markdown(f'<div class="gapkey"><span><i></i>{html.escape(name)}</span><span><i class="o"></i>{html.escape(title)}</span></div>', unsafe_allow_html=True)
    with st.container(height=560, border=False, key="gaps"):
        st.markdown(rows, unsafe_allow_html=True)


def neighborhood_view():
    c.style(c.SLATE["ramp"])
    hoods, _, city = summaries()
    hoods = hoods[hoods.population >= 1000]
    a, b, e = st.columns([1.3, .8, .8], vertical_alignment="bottom")
    borough = a.segmented_control("Borough", BOROUGHS, default="Queens", required=True, key="hood_borough", label_visibility="collapsed")
    name = b.selectbox("Neighborhood", sorted(hoods[hoods.borough == borough].neighborhood), key=f"hood_{borough}")
    every = sorted(zip(hoods.neighborhood, hoods.borough))
    other = e.selectbox("Compare with", [None, *[x for x in every if x != (name, borough)]], key="compare",
                        format_func=lambda x: f"{x[0]}, {x[1]}" if x else "New York City")
    one = lambda n, b: hoods[(hoods.neighborhood == n) & (hoods.borough == b)].iloc[0]
    h, o = one(name, borough), one(*other) if other else city
    title = other[0] if other else "City"
    if title == name:  # the same name can exist in two boroughs
        title = f"{title}, {other[1]}"

    top = ["population", "income", "poverty", "under18", "over65", "no_car"]
    vs = f" <em>and {html.escape(title)}</em>" if other else f", <em>{borough}</em>"
    st.markdown(f'<div class="where">{html.escape(name)}{vs}</div>', unsafe_allow_html=True)
    with st.container(key="place"):
        for col, m in zip(st.columns(6), top):
            col.metric(label(m), show(m, h[m]), f"{'vs' if other else title} {show(m, o[m])}" if other or m != "population" else None, delta_color="off", delta_arrow="off")
    left, right = st.columns([1.15, 1], gap="medium")
    with left:
        c.caption("Minutes on foot to every kind of place")
        gaps(compared((name, borough), other), name, title)
    with right:
        rows = [(label(m), show(m, h[m]), show(m, o[m])) for m in MEASURES if m not in top]
        c.caption("About the area")
        st.dataframe(pd.DataFrame(rows, columns=["Measure", "here", "there"]), hide_index=True, height=236, width="stretch",
                     column_config={"here": name, "there": title})
        t = c.load()["tracts"]
        t = t[["geoid", "borough"]].assign(band=np.nan, a=t.neighborhood, b=[f"{p:,} residents" for p in t.population], c="")
        t.attrs["ramp"] = c.SLATE["ramp"]
        for col, (n, b) in zip(st.columns(2) if other else [st.container()], [(name, borough), *([other] if other else [])]):
            with col:
                if other:
                    c.caption(n)
                c.draw([c.tract_layer(t, b, False)], b, (n, b), "hoodmap" if (n, b) == (name, borough) else "hoodmap_other", 300 if not other else 268, tools=(n, b) == (name, borough) and not other, card=False)


# ---------- Near me ----------
@st.cache_data(ttl=3600, show_spinner=False)
def find(text):
    return geo.locate(text)


def closest(lat, lon):
    """Nearest place of every type to one point, on foot."""
    d = c.load()
    p = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(CRS_FT).iloc[0]
    to_place, to_edge, _ = c.walks_from(p.x, p.y)
    q = d["places"].assign(minutes=to_place)
    out = q.loc[q.groupby("type").minutes.idxmin()].set_index("type").reindex(TYPE_SECTOR)
    e = d["edges"].assign(minutes=to_edge)
    e = e.loc[e.minutes.idxmin()]
    same = q[(q["type"] == "Parks") & (q.name == e["name"])]
    if len(same):  # time to the park's edge, pin at its middle
        out.loc["Parks", same.columns.drop(["type", "minutes"])] = same.loc[same.minutes.idxmin()].drop(["type", "minutes"])
    out.loc["Parks", "minutes"] = e.minutes
    return out.reset_index(names="type"), (p.x, p.y)


def near_view():
    c.style(c.SLATE["ramp"])
    st.session_state.setdefault("address", "120-55 Queens Blvd, Queens")
    with st.container(key="find"):
        text = st.text_input("Address", key="address", icon=":material/search:", label_visibility="collapsed", placeholder="Street number, street, borough")
        st.caption("Looked up by the city's GeoSearch service.")
    try:
        hit = find(text) if text.strip() else None
    except Exception:
        st.warning("The address service is not answering. Try again in a minute.")
        return
    if not hit or not c.in_city(hit[1], hit[2]):
        st.info("No match in New York City. Try a street number, street and borough.")
        return
    spots, (x, y) = closest(hit[1], hit[2])
    left, right = st.columns([1, 1.15], gap="medium")
    with left:
        place, _, rest = hit[0].partition(", ")
        st.markdown(f'<div class="where">{html.escape(place.title())} <em>{html.escape(rest.removesuffix(", USA"))}</em></div>', unsafe_allow_html=True)
        me = pd.DataFrame([dict(lat=hit[1], lon=hit[2], name="You are here", detail="", address=hit[0], type="You are here")])
        close = spots[spots.minutes < 60]
        close = close.assign(detail=close.type + " · " + close.minutes.map(c.minutes) + " on foot")
        c.draw([*c.places_layers(close, None, "near", always=True), *c.places_layers(me, None, "me", always=True)],
               key="nearmap", height=690, at=(hit[1], hit[2], 14.6))
        c.caption("Crimes reported within ¼ mile, latest 12 months")
        near = crime_nearby(x, y)
        st.dataframe(pd.DataFrame(near, columns=["Type", "Here", "Typical in city"]), hide_index=True, width="stretch", column_config={
            "Typical in city": st.column_config.NumberColumn(help="Half of residents have fewer than this within ¼ mile, half have as many or more.")})
    with right:
        c.caption("Closest of each kind, on foot")
        cols = st.columns(3)
        for i, s in enumerate(["Healthcare", "Transportation", "Education", "Safety", "Food", "Community"]):
            rows = "".join(f'<div class="near">{pins.small(r.type)}<div>{r.type}<small>{html.escape(r.name_) if r.minutes < np.inf else "Not reachable on foot"}</small></div>'
                           f'<b class="{"" if round(r.minutes) <= 20 else "far"}">{c.minutes(r.minutes)}</b></div>'
                           for r in spots[spots.sector == s].rename(columns={"name": "name_"}).itertuples())
            cols[i % 3].markdown(f'<div class="sec"><i style="--c:{SECTORS[s]["ramp"][3]}"></i>{s}</div>{rows}', unsafe_allow_html=True)


VIEWS = {"Access": access_view, "Need": need_view, "What if": whatif_view, "Crime": crime_view, "Area data": area_view, "Neighborhood": neighborhood_view, "Near me": near_view}
