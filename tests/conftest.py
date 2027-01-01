import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "app")]


@pytest.fixture(scope="session")
def places():
    return pd.read_parquet(ROOT / "data/processed/places.parquet")


@pytest.fixture(scope="session")
def tracts():
    return gpd.read_parquet(ROOT / "data/processed/tracts.parquet")
