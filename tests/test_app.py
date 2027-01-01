"""Open every view and filter and make sure nothing breaks and the numbers add up."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import locate
from config import BOROUGHS, MEASURES, SECTORS

APP = str(Path(__file__).resolve().parents[1] / "app/streamlit_app.py")
TYPES = [(s, t) for s, v in SECTORS.items() for t in v["types"]]


@pytest.fixture(scope="module")
def places(places):
    return places[places.in_city]


def run(**state):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


def count(**state):
    return int({m.label: m.value for m in run(**state).metric}["Places"].replace(",", ""))


@pytest.mark.parametrize("sector,kind", TYPES)
def test_access_every_type(sector, kind, places):
    assert count(sector=sector, **{f"type_{sector}": kind}) == (places["type"] == kind).sum()


@pytest.mark.parametrize("sector,kind", TYPES)
def test_need_every_type(sector, kind):
    at = run(view="Need", sector=sector, **{f"type_{sector}": kind})
    assert len(at.dataframe[0].value) > 150


@pytest.mark.parametrize("sector,kind", TYPES)
def test_whatif_every_type(sector, kind):
    at = run(view="What if", sector=sector, **{f"type_{sector}": kind})
    assert at.metric[0].value == f"{at.dataframe[0].value.close.iloc[0]:,}"  # opens on the best area


@pytest.mark.parametrize("sector", [s for s in SECTORS if s != "Transportation"])
@pytest.mark.parametrize("view", ["Access", "Need"])
def test_by_transit(view, sector):
    on_foot, ride = run(view=view, sector=sector), run(view=view, sector=sector, travel="Subway & bus")
    a, b = on_foot.dataframe[0].value, ride.dataframe[0].value
    assert a.minutes.mean() > b.minutes.mean()


def test_whatif_choices(monkeypatch):
    """An area, an address, and a borough that does not hold the chosen area."""
    import locate
    import streamlit as st
    st.cache_data.clear()
    monkeypatch.setattr(locate, "locate", lambda text: ("City Hall", 40.7128, -74.0060) if text == "ok" else None)
    at = run(view="What if", spot=("area", "36081000102"))
    assert "Hunters Point" in " ".join(m.value for m in at.markdown) or "Long Island City" in " ".join(m.value for m in at.markdown)
    at.text_input(key="try_address").set_value("ok").run()
    assert not at.exception and any("One more in City Hall" in m.value for m in at.markdown)
    at.text_input(key="try_address").set_value("nowhere").run()
    assert not at.exception and at.info
    at = run(view="What if", spot=("area", "36081000102"), borough="Bronx")
    assert at.metric[0].value == f"{at.dataframe[0].value.close.iloc[0]:,}"


def test_compare_two_neighborhoods():
    at = run(view="Neighborhood", hood_borough="Queens", hood_Queens="Astoria (Central)", compare=("Riverdale-Spuyten Duyvil", "Bronx"))
    d = at.dataframe[0].value
    assert len(d) == len(TYPES) and (d.more - (d.here - d.there)).abs().max() < 1e-6
    assert any("Riverdale" in m.delta for m in at.metric)
    one = run(view="Neighborhood", hood_borough="Bronx", hood_Bronx="Riverdale-Spuyten Duyvil").dataframe[0].value.set_index("type").here
    assert (one - d.set_index("type").there).abs().max() < 1e-6


@pytest.mark.parametrize("measure", MEASURES)
def test_area_every_measure(measure):
    g = MEASURES[measure][0]
    at = run(view="Area data", topic=g, **{f"measure_{g}": measure})
    assert len(at.dataframe[0].value) > 150


@pytest.mark.parametrize("borough", BOROUGHS)
def test_each_borough(borough):
    run(view="Need", borough=borough)
    run(view="Area data", borough=borough)
    at = run(view="Neighborhood", hood_borough=borough)
    assert len(at.dataframe[0].value) == len(TYPES)


@pytest.mark.parametrize("sector", SECTORS)
def test_boroughs_add_up(sector, places):
    kind = SECTORS[sector]["types"][0]
    assert sum(count(sector=sector, borough=b) for b in BOROUGHS) == (places["type"] == kind).sum()


def test_school_filter_adds_up(places):
    n = [count(sector="Education", type_Education="High schools", run_by=r) for r in ("Public", "Charter", "Private")]
    assert sum(n) == (places["type"] == "High schools").sum()


@pytest.mark.parametrize("hit,shown", [
    (("City Hall, New York", 40.7128, -74.0060), "markdown"), (None, "info"), (("Albany", 42.65, -73.75), "info")])
def test_near_me(monkeypatch, hit, shown):
    import streamlit as st
    st.cache_data.clear()
    monkeypatch.setattr(locate, "locate", lambda text: hit)
    at = run(view="Near me", address=str(hit))
    assert bool(at.info) == (shown == "info")
    if shown == "markdown":
        assert any("Hospitals" in m.value for m in at.markdown)


@pytest.mark.parametrize("look", ["Streets", "Satellite", "3D"])
@pytest.mark.parametrize("view", ["Access", "Need", "What if", "Area data", "Neighborhood"])
def test_map_looks(look, view):
    run(view=view, look=look)
    run(view=view, look=look, shade=False)


def test_every_type_has_a_pin():
    import pins
    image, where = pins.atlas()
    assert image.startswith("data:image/svg+xml") and set(where) == {t for _, t in TYPES} | {pins.HERE}


from config import CRIME_TYPES, MAJOR  # noqa: E402


@pytest.fixture(scope="module")
def crimes():
    import pandas as pd
    from config import OUT
    return pd.read_parquet(OUT / "crime.parquet")


@pytest.mark.parametrize("kind", CRIME_TYPES)
def test_crime_every_type(kind, crimes):
    for per in ("Reports", "Per 1,000 residents"):
        at = run(view="Crime", crime_type=kind, crime_per=per)
        want = crimes[crimes.recent & crimes.kind.isin(MAJOR if kind == "All major crimes" else [kind])]
        assert at.metric[0].value == f"{len(want):,}"
        assert len(at.dataframe[0].value) > 150


@pytest.mark.parametrize("borough", BOROUGHS)
def test_crime_boroughs(borough, crimes):
    at = run(view="Crime", crime_type="Shootings", borough=borough)
    assert at.metric[0].value == f"{(crimes.recent & (crimes.kind == 'Shootings') & (crimes.borough == borough)).sum():,}"


def test_remembered_filters_leave_maps_alone(monkeypatch):
    """The app copies remembered filters on every click; doing that to a map or table crashes it."""
    import common
    import streamlit as st
    seen = []
    for name in ("pydeck_chart", "dataframe"):
        real = getattr(st, name)
        monkeypatch.setattr(st, name, lambda *a, _real=real, **k: (seen.append(k.get("key")), _real(*a, **k))[1])
    for view in ("Access", "Need", "What if", "Crime", "Area data", "Neighborhood", "Near me"):
        run(view=view)
    seen = [k for k in seen if k]
    assert len(seen) >= 10
    assert not [k for k in seen if k.startswith(common.KEEP)]


def test_clicks_read_their_own_widget(monkeypatch):
    """A tick in the table must read the table, a click on the map the map."""
    import streamlit as st
    import views
    seen, asked = {}, []
    for name in ("pydeck_chart", "dataframe"):
        real = getattr(st, name)
        monkeypatch.setattr(st, name, lambda *a, _real=real, _n=name, **k: (seen.update({_n: (k["key"], k["on_select"])}), _real(*a, **k))[1])
    monkeypatch.setattr(views, "set_spot", lambda key, kind: asked.append(key))
    run(view="What if")
    for key, click in seen.values():
        click()
    assert asked == [key for key, _ in seen.values()] and len(set(asked)) == 2


def test_whatif_address_outside_the_borough():
    at = run(view="What if", spot=("address", ("City Hall", 40.7128, -74.0060)), borough="Bronx")
    assert not any("City Hall" in m.value for m in at.markdown)
