"""Paths and constants shared by the ingestion modules."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
PROVENANCE_PATH = DATA_DIR / "provenance.json"

# Generic, non-identifying User-Agent (no personal info).
USER_AGENT = "Mozilla/5.0 (compatible; mbm-open-data-pipeline/0.1; research use)"

TREASURY_BASE = "https://municipaldata.treasury.gov.za/api/cubes"
CENSUS_PDF_URL = "https://census.statssa.gov.za/assets/documents/2022/Census_2022_Municipal_factsheet-Web.pdf"
CENSUS_PDF_NAME = "statssa_census2022_municipal_factsheet.pdf"
MM_PROFILE_BASE = "https://municipalmoney.gov.za/profiles"
WIKI_API_URL = (
    "https://en.wikipedia.org/w/api.php?action=parse&page=List_of_municipalities_in_South_Africa"
    "&prop=text&format=json&formatversion=2"
)

# Financial years (year in which the financial year ENDS) to pull.
FINANCIAL_YEARS = (2023, 2024, 2025)
# Audit opinion history to pull (inclusive).
AUDIT_YEARS = tuple(range(2018, 2026))

# Politeness settings
MAX_WORKERS = 4
REQUEST_TIMEOUT = (15, 180)  # connect, read (seconds)
MAX_RETRIES = 5
BACKOFF_BASE = 2.0
MIN_REQUEST_INTERVAL = 0.2  # seconds between requests (per thread)

# Tolerances
MISMATCH_TOLERANCE = 0.02  # 2 % cross-source discrepancy threshold
