"""Checks on the crime table."""
import pandas as pd
import pytest

from config import CRIMES, OUT, RAW, VIOLENT


@pytest.fixture(scope="module")
def d():
    return pd.read_parquet(OUT / "crime.parquet")


@pytest.fixture(scope="module")
def raw():
    return pd.read_csv(RAW / "crime.csv", dtype=str, keep_default_na=False)


def test_two_full_years(d):
    assert d[d.recent].month.nunique() == d[~d.recent].month.nunique() == 12
    assert d[d.recent].month.min() == d[~d.recent].month.max() + pd.DateOffset(months=1)


def test_no_report_twice(raw):
    assert not raw.cmplnt_num.duplicated().any()


@pytest.mark.parametrize("kind", CRIMES)
def test_every_report_is_kept(d, raw, kind):
    level, names = CRIMES[kind]
    assert (d.kind == kind).sum() == (raw.ofns_desc.isin(names) & raw.law_cat_cd.isin(level)).sum() > 0


def test_sex_crimes_sit_at_station_houses_so_are_left_out(d, raw):
    """The reason for leaving them out must still hold: about one spot per precinct."""
    s = raw[raw.ofns_desc.isin(["RAPE", "SEX CRIMES"])]
    assert len(s) > 1000 and s.latitude.nunique() < 120
    left = raw[(raw.law_cat_cd == "FELONY") & ~raw.ofns_desc.isin(["RAPE", "SEX CRIMES"])]
    assert d.felony.sum() == len(left)


def test_nearly_all_are_placed(d):
    """Also catches swapped latitude and longitude in the shootings file."""
    assert d.geoid.notna().mean() > .999
    assert d[d.kind == "Shootings"].geoid.notna().mean() > .99


def test_tract_counts_match(d, tracts):
    r = d[d.recent & d.geoid.notna()]
    assert tracts.felonies.sum() == r.felony.sum() and tracts.violent.sum() == r.kind.isin(VIOLENT).sum()
