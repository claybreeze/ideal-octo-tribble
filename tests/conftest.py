"""Shared fixtures for the QA test-suite (real data under data/processed, built DB)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PROCESSED = ROOT / "data" / "processed"


@pytest.fixture(scope="session")
def muni():
    return pd.read_csv(PROCESSED / "municipalities.csv")


@pytest.fixture(scope="session")
def active(muni):
    return muni[muni.status == "active"].copy()


@pytest.fixture(scope="session")
def fin():
    return pd.read_csv(PROCESSED / "financials.csv")


@pytest.fixture(scope="session")
def audit():
    return pd.read_csv(PROCESSED / "audit_opinions.csv")


@pytest.fixture(scope="session")
def missing_log():
    return pd.read_csv(PROCESSED / "missing_data_log.csv")


@pytest.fixture(scope="session")
def bench(muni, fin, audit):
    from src.model import build_benchmark
    return build_benchmark(muni, fin, audit)
