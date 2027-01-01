"""Data loading, colours, map layers and small display pieces shared by all views."""
import base64
import html
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pins  # noqa: E402
import walk  # noqa: E402
from access import reach  # noqa: E402
from config import BOROUGHS, CRS_FT, FT_PER_MILE, OUT, SECTORS, TRAVEL, TYPE_SECTOR  # noqa: E402

CITY = "All boroughs"
GREY = "#ececec"
SLATE = {"color": "#5b6f8c", "ramp": ["#eef1f5", "#cbd4e0", "#97a7bd", "#53688a", "#22314a"]}
VIEWS = {CITY: (40.703, -73.975, 9.4), "Bronx": (40.849, -73.848, 11.1), "Brooklyn": (40.652, -73.95, 10.75),
         "Manhattan": (40.785, -73.968, 10.7), "Queens": (40.675, -73.835, 10.25), "Staten Island": (40.573, -74.15, 10.85)}
LABELS = pd.DataFrame([("BRONX", 40.875, -73.735), ("BROOKLYN", 40.545, -73.985), ("MANHATTAN", 40.79, -74.045),
                       ("QUEENS", 40.70, -73.655), ("STATEN ISLAND", 40.515, -74.07)], columns=["t", "lat", "lon"])


def rgb(hex_, alpha=255):
    return [int(hex_[i:i + 2], 16) for i in (1, 3, 5)] + [alpha]


def _round(g):
    def r(c):
        return [round(v, 5) for v in c] if isinstance(c[0], float) else [r(x) for x in c]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


@st.cache_resource(show_spinner="Loading the city")
def load():
    tracts = gpd.read_parquet(OUT / "tracts.parquet")
    shapes = json.loads(tracts[["geoid", "geometry"]].to_json())
    lines = {f: gpd.read_parquet(OUT / f"{f}.parquet") for f in ("boroughs", "neighborhoods")}
    # Outlines only: drop piers and islets so borough borders read cleanly.
    b = lines["boroughs"].to_crs(2263).explode()
    b = b[b.area > 4e6]
    lines["boroughs"] = b.assign(geometry=b.buffer(250).buffer(-500).buffer(250).simplify(120)).to_crs(4326)
    return {"places": pd.read_parquet(OUT / "places.parquet"), "edges": pd.read_parquet(OUT / "park_edges.parquet"), "travel": walk.table(), "homes": walk.homes(),
            "tracts": pd.DataFrame(tracts.drop(columns="geometry")),
            "geo": {f["properties"]["geoid"]: _round(f["geometry"]) for f in shapes["features"]}, **lines}


@st.cache_data(max_entries=120)
def analyse(kind, run_by="All", mode="Walk"):
    """Places of one type, and every tract with its time to the nearest one."""
    d = load()
    p = d["places"][d["places"]["type"] == kind]
    if run_by != "All":
        p = p[p.run_by == run_by]
    return p, reach(d["tracts"], d["travel"], kind, run_by, mode)


@st.cache_resource(show_spinner="Loading the streets")
def streets():
    """The walking network, and where every place sits on it."""
    net, d = walk.Streets(), load()
    return net, net.snap(d["places"].x, d["places"].y), net.snap(d["edges"].x, d["edges"].y), net.snap(d["homes"].x, d["homes"].y)


@st.cache_data(ttl=3600, max_entries=50, show_spinner=False)
def walks_from(x, y):
    """Minutes on foot from one spot to every place, park edge and starting address."""
    net, *points = streets()
    every = net.minutes_from(x, y)
    return [every[node] + gap / walk.FT_PER_MINUTE for node, gap in points]


def in_city(lat, lon):
    t = load()["tracts"]
    p = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(CRS_FT).iloc[0]
    return np.hypot(t.x - p.x, t.y - p.y).min() <= 2 * FT_PER_MILE


def minutes(v):
    """5 min, 1 h 20"""
    if not v < 1e4:
        return "–"
    v = max(1, round(v))
    return f"{v} min" if v < 60 else f"{v // 60} h {v % 60:02d}"


def travel_picker(kind, key="travel"):
    """Walking, or subway and bus. Time to a stop or station is always on foot."""
    if TYPE_SECTOR[kind] == "Transportation":
        return "Walk"
    icons = {"Walk": ":material/directions_walk:", "Subway & bus": ":material/directions_bus:"}
    return st.segmented_control("Travel by", list(TRAVEL), default="Walk", required=True, key=key, label_visibility="collapsed",
                                format_func=lambda m: f"{icons[m]} {m}")


def style(ramp):
    """The look of the page, in the colors of the sector on screen."""
    dots = "".join(f'[aria-label="Sector"] button:nth-of-type({i}){{--c:{v["ramp"][3]}}}' for i, v in enumerate(SECTORS.values(), 1))
    st.html(f"<style>{(pins.ICONS.parent / 'style.css').read_text(encoding='utf-8')}"
            f":root{{--accent:{ramp[3]};--bright:{ramp[2]};--tint:{ramp[0]}}}{dots}</style>")


def sign(views):
    """The header: name on the left, views on the right."""
    with st.container(key="sign"):
        a, b = st.columns([1, 2.6], vertical_alignment="center")
        a.markdown('<div class="brand" role="heading" aria-level="1"><svg viewBox="0 0 34 34" aria-hidden="true"><circle cx="17" cy="17" r="17" fill="#fff"/>'
                   '<path d="M17 6.500c-4.500 0-7.700 3.300-7.700 7.500 0 5.300 7.700 13.500 7.700 13.500s7.700-8.200 7.700-13.500c0-4.200-3.200-7.500-7.700-7.500z" fill="#111"/>'
                   '<circle cx="17" cy="14" r="2.900" fill="#fff"/></svg>NYC Access Explorer</div>', unsafe_allow_html=True)
        return b.segmented_control("View", list(views), default="Access", required=True, key="view", label_visibility="collapsed")


def caption(text):
    st.markdown(f'<div class="cap" role="heading" aria-level="2">{text}</div>', unsafe_allow_html=True)


def answer(label, value, facts, help=None):
    """One big number, then smaller facts: (label, value, help)."""
    with st.container(key="answer"):
        with st.container(key="big"):
            st.metric(label, value, help=help)
        for col, (name, v, h) in zip(st.columns(len(facts)), facts):
            col.metric(name, v, help=h)


def bars(rows, on=None):
    """rows: (label, share 0-1, text, optional second text)."""
    st.markdown("".join(
        f'<div class="bar {"" if len(r) > 3 else "one"} {"on" if r[0] == on else ""}"><div>{r[0]}</div>'
        f'<s><u style="width:{max(100 * r[1], .5):.1f}%"></u></s>{"".join(f"<span>{x}</span>" for x in r[2:])}</div>'
        for r in rows), unsafe_allow_html=True)


def legend(ramp, labels, dot=None, grey="No residents", can_hide=False, extra=""):
    d = extra + (f'<span class="pin">{pins.small(dot)}{dot}</span>' if dot else "")
    if not st.session_state.get("shade", True) and (dot or can_hide) and not extra:
        ramp, grey = [], None
    s = "".join(f'<span><i style="background:{c}"></i>{b}</span>' for c, b in zip(ramp, labels))
    g = f'<span class="none"><i style="background:{GREY}"></i>{grey}</span>' if grey else ""
    st.markdown(f'<div class="leg">{d}<div class="ramp">{s}</div>{g}</div>', unsafe_allow_html=True)


def tract_layer(table, borough, shade=None):
    """table: geoid, borough, band (0-4 or NaN), a, b, c (tooltip lines), and `ramp` in attrs."""
    geo, ramp, out = load()["geo"], table.attrs["ramp"], []
    shade = st.session_state.get("shade", True) if shade is None else shade
    strong = LOOKS[look()][2]
    for r in table.itertuples():
        inside = borough in (CITY, r.borough)
        fill = rgb(ramp[int(r.band)], strong + 12 * int(r.band)) if inside and r.band == r.band else rgb(GREY, 60 if inside else 0)
        if not shade:
            fill = [255, 255, 255, 0]
        out.append({"type": "Feature", "geometry": geo[r.geoid], "properties": {
            "fill": fill, "line": [255, 255, 255, 110 if shade and inside else 0], "a": r.a, "b": r.b, "c": r.c, "geoid": r.geoid}})
    return pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": out}, id="tracts",
                     get_fill_color="properties.fill", get_line_color="properties.line", line_width_min_pixels=.4,
                     pickable=True)


def outline(shapes, id_, width, color):
    return pdk.Layer("GeoJsonLayer", json.loads(shapes[["geometry"]].to_json()), id=id_, filled=False,
                     get_line_color=color, line_width_min_pixels=width)


def places_layers(points, kind, id_="pins", grow=1, always=False):
    """Pins with icons. Large sets start as dots and turn into pins as you zoom in."""
    image, where = pins.atlas()
    d = points[["lat", "lon"]].round(6).assign(a=points.name, b=points.detail, c=points.address,
                                               icon=points["type"] if kind is None else kind)
    d["b"], d["c"] = d.b.where(d.b != "", d.c), d.c.where(d.b != "", "")  # no blank line when there is no detail
    n = len(d)
    smallest = 38 if always else 0 if n > 900 else (34 if n < 80 else 26 if n < 250 else 20) * grow
    if grow > 1.5 and 900 < n < 5000:  # a neighborhood is selected, so there is room
        smallest = 26
    layers = []
    if not smallest:
        r = 1.2 if n > 9000 else 1.6 if n > 4000 else 2.3
        layers.append(pdk.Layer(
            "ScatterplotLayer", d, id=f"{id_}_dots", get_position="[lon, lat]", get_fill_color=rgb(pins.ink(TYPE_SECTOR[kind])),
            get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=.4, get_radius=12, radius_min_pixels=r * grow,
            radius_max_pixels=5, pickable=True))
    layers.append(pdk.Layer(
        "IconLayer", d, id=id_, icon_atlas=pdk.types.String(image), icon_mapping=where, get_icon="icon",
        get_position="[lon, lat]", get_size=120, size_units=pdk.types.String("meters"), size_min_pixels=smallest,
        size_max_pixels=max(46, smallest), pickable=True))
    return layers


def spots_layer(d, color):
    """One dot per location, bigger where more was reported."""
    biggest = max(d.n.max(), 1) if len(d) else 1
    d = d.assign(size=6 + 34 * np.sqrt(d.n / biggest))
    return pdk.Layer("ScatterplotLayer", d, id="spots", get_position="[lon, lat]", get_radius="size", get_fill_color=[*rgb(color)[:3], 190],
                     get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=.6, radius_min_pixels=2.5, radius_max_pixels=22,
                     pickable=True)


def hood_shape(focus):
    n = load()["neighborhoods"]
    return n[(n.neighborhood == focus[0]) & (n.borough == focus[1])]


def base(name):
    """A map background made by src/basemaps.py, as a data address."""
    return "data:application/json;base64," + base64.b64encode((pins.ICONS.parent / "maps" / f"{name}.json").read_bytes()).decode()


LOOKS = {"Streets": (base("streets"), 0, 120), "Satellite": (base("satellite"), 0, 95),
         "3D": (base("3d"), 55, 95)}  # background, tilt, strength of the area shading


# Names of the filters that are remembered. Maps and tables must not match: Streamlit refuses to let them be set.
KEEP = ("type_", "measure_", "sector", "borough", "run_by", "topic", "hood_", "address", "look", "shade", "crime_per", "crime_type", "travel", "compare")


def look():
    return st.session_state.get("look") or "Streets"


def map_tools(shading):
    """Background and shading switches, on top of the map's corner."""
    icons = {"Streets": ":material/map:", "Satellite": ":material/satellite_alt:", "3D": ":material/apartment:"}
    st.session_state.setdefault("look", "Streets")
    st.session_state.setdefault("shade", True)
    with st.container(key="maptools", horizontal=True, vertical_alignment="center"):
        st.segmented_control("Map", list(LOOKS), required=True, key="look", label_visibility="collapsed",
                             format_func=lambda k: f"{icons[k]} {k}")
        if shading:
            st.toggle("Shading", key="shade")


def draw(layers, borough=CITY, focus=None, key="map", height=600, at=None, on_select="rerun", tools=True, shading=False, card=True):
    """Add outlines and labels, pick the view, show the map, and describe what was clicked."""
    style_url, pitch, _ = LOOKS[look()]
    edge = load()["boroughs"]
    if borough != CITY:
        edge = edge[edge.borough == borough]
    line = [255, 255, 255] if look() == "Satellite" else [60, 60, 60]
    if at:
        lat, lon, zoom = at
    else:
        layers = [layers[0], outline(edge, "boroughs", 1.6, line), *layers[1:]]
        lat, lon, zoom = VIEWS[borough]
    if focus and not at:
        n = hood_shape(focus)
        layers[0].opacity = .55  # zoomed in: let the streets show through
        layers.insert(2, outline(n, "focus", 3.5, [255, 214, 0] if look() == "Satellite" else [25, 25, 25]))
        x0, y0, x1, y1 = n.total_bounds
        span = max((x1 - x0) * .76, y1 - y0)
        lat, lon, zoom = (y0 + y1) / 2, (x0 + x1) / 2, float(np.clip(12.6 + np.log2(.045 / span), 11.5, 14.5)) + float(np.log2(height / 640))
    elif borough == CITY and not at:
        layers.append(pdk.Layer("TextLayer", LABELS, id="labels", get_position="[lon, lat]", get_text="t", get_size=13,
                                get_color=[70, 70, 70], background=True, get_background_color=[255, 255, 255, 225],
                                background_padding=[5, 3], font_weight=700, font_family=pdk.types.String("Arial")))
    if look() == "3D" and (focus or at):
        zoom = max(zoom, 15)
    deck = pdk.Deck(
        layers=layers, initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=zoom, pitch=pitch, bearing=-18 if pitch else 0),
        map_provider="carto", map_style=style_url, tooltip={"html": "<b style='font-size:15px'>{a}</b><br>{b}<br><span style='color:#5a616c'>{c}</span>", "style": {
            "background": "#fff", "color": "#14171c", "fontSize": "13.5px", "fontFamily": "Archivo, Arial, sans-serif", "lineHeight": "1.45",
            "border": "none", "borderRadius": "8px", "boxShadow": "0 3px 14px rgba(0,0,0,.28)", "padding": "10px 14px"}})
    with st.container(key=f"mapbox_{key}"):
        if tools:
            map_tools(shading)
        picked = st.pydeck_chart(deck, height=height, key=key, on_select=on_select, selection_mode="single-object")
    if look() == "3D" and not (focus or at):
        st.caption("Zoom in to see the buildings.")
    found = [x[0] for x in picked.selection.objects.values() if x]
    if card and found:
        with st.container(key=f"card_{key}"):
            place_card(found[0]) if "icon" in found[0] else area_card(found[0]["properties"]) if "properties" in found[0] else None


def open_hood(name, borough):
    st.session_state.update({"view": "Neighborhood", "hood_borough": borough, f"hood_{borough}": name})


def area_card(p):
    """The clicked area, and a way to its neighborhood page."""
    t = load()["tracts"]
    r = t[t.geoid == p["geoid"]].iloc[0]
    people = t.population[(t.neighborhood == r.neighborhood) & (t.borough == r.borough)].sum()
    a, b = st.columns([3, 1.15], vertical_alignment="center")
    lines = " · ".join(html.escape(x) for x in (p["b"], p["c"]) if x)
    a.markdown(f'<div class="card"><div><b>{html.escape(r.neighborhood)}</b>, {r.borough}<small>{lines}</small></div></div>', unsafe_allow_html=True)
    if people >= 1000:  # the smallest area the Neighborhood view lists
        b.button("See neighborhood", on_click=open_hood, args=(r.neighborhood, r.borough), width="stretch")


def place_card(p):
    link = f"https://www.google.com/maps/dir/?api=1&destination={p['lat']},{p['lon']}"
    lines = " · ".join(html.escape(x) for x in (p["icon"], p.get("b"), p.get("c")) if x)
    st.markdown(f'<div class="card">{pins.small(p["icon"], 44)}<div><b>{html.escape(p["a"])}</b><small>{lines}</small></div>'
                f'<a href="{link}" target="_blank" rel="noopener">Directions</a></div>', unsafe_allow_html=True)


def hood_table(df, first, label, fmt, borough, key, extra=None, height=318, color=None):
    """Ranked neighborhoods; ticking one returns (neighborhood, borough) so the map can zoom to it."""
    cols = [first, "neighborhood"] + (["borough"] if borough == CITY else []) + list(extra or {})
    top = float(df[first].max()) if len(df) else 1
    pick = st.dataframe(df[cols], hide_index=True, height=height, width="stretch", on_select="rerun",
                        selection_mode="single-row", key=key, column_config={
                            first: st.column_config.ProgressColumn(label, format=fmt, min_value=0, max_value=top or 1, color=color, width=78 if extra else 120),
                            "neighborhood": st.column_config.TextColumn("Neighborhood", width=165 if extra else 190), "borough": st.column_config.TextColumn("Borough", width=88),
                            **(extra or {})})
    sel = pick.selection.rows
    return tuple(df.loc[sel[0], ["neighborhood", "borough"]]) if sel and sel[0] < len(df) else None


def borough_picker(col=st):
    return col.segmented_control("Borough", [CITY, *BOROUGHS], default=CITY, required=True, key="borough", label_visibility="collapsed")


@st.dialog("About this app", width="large")
def about():
    for tab, name in zip(st.tabs(["Terms", "Privacy", "Credits"]), ("TERMS", "PRIVACY", "CREDITS")):
        text = (OUT.parents[1] / f"{name}.md").read_text(encoding="utf-8")
        tab.markdown(text.split("\n", 1)[1].replace("\n## ", "\n#### "))  # the tab is the title


def footer():
    with st.container(key="foot", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.caption("Estimates from public data. Not for emergencies (call 911), or for medical, legal or housing decisions. Independent: not affiliated with any agency.")
        if st.button("Terms, privacy and credits", type="tertiary"):
            about()
