"""Reconciliation tests against the committed outputs in data/processed + data/provenance.json."""
import json
import re
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_METRICS = [
    "total_operating_revenue", "total_operating_expenditure", "employee_related_costs", "councillor_remuneration",
    "repairs_and_maintenance", "capital_expenditure", "ppe_carrying_value", "cash_and_equivalents",
    "consumer_debtors_total", "trade_creditors_total", "service_charges_revenue", "property_rates_revenue",
    "transfers_and_subsidies_revenue", "uifw_expenditure",
]
YEARS = (2023, 2024, 2025)
MODEL_YEAR = 2025


def test_active_counts_exactly_257(muni, active):
    assert len(active) == 257
    assert active.category.value_counts().to_dict() == {"B": 205, "C": 44, "A": 8}


def test_register_has_292_with_35_disestablished(muni):
    assert len(muni) == 292
    assert (muni.status != "active").sum() == 35
    assert set(muni.status) == {"active", "disestablished"}


def test_no_duplicate_codes(muni, fin, audit):
    assert muni.demarcation_code.is_unique
    assert not fin.duplicated(["demarcation_code", "financial_year_end", "metric"]).any()
    assert not audit.duplicated(["demarcation_code", "financial_year_end"]).any()


def test_active_codes_well_formed(active):
    assert active.demarcation_code.str.match(r"^[A-Z]{2,3}\d{0,3}$").all()
    assert active.demarcation_code.str.strip().eq(active.demarcation_code).all()


def test_every_active_has_population_households_area(active):
    for c in ("population_2011", "population_2022", "households_2022", "area_km2", "avg_household_size_2022",
              "growth_rate_2011_2022", "density_per_km2"):
        assert active[c].notna().all(), c
        assert (active[c] > 0).all() or c == "growth_rate_2011_2022", c


def test_every_active_has_miif_and_parent(active):
    assert (active.miif_category.fillna("") != "").all()
    assert set(active.miif_category) == {"A", "B1", "B2", "B3", "B4", "C1", "C2"}
    locals_ = active[active.category == "B"]
    assert locals_.parent_code.isin(active[active.category == "C"].demarcation_code).all()


def test_miif_consistent_with_category(active):
    assert (active[active.category == "A"].miif_category == "A").all()
    assert active[active.category == "B"].miif_category.isin(["B1", "B2", "B3", "B4"]).all()
    assert active[active.category == "C"].miif_category.isin(["C1", "C2"]).all()


def test_households_consistent_with_pop_over_size(active):
    est = active.population_2022 / active.avg_household_size_2022
    assert ((active.households_2022 - est).abs() / est < 0.005).all()


def test_density_consistent_with_pop_over_area(active):
    est = active.population_2022 / active.area_km2
    # density is stored rounded to 2 dp, so allow half a unit in the 2nd decimal (matters for NC density < 1/km2)
    ok = ((active.density_per_km2 - est).abs() <= 0.0051) | ((active.density_per_km2 - est).abs() / est < 0.005)
    assert ok.all(), active.loc[~ok, ["demarcation_code", "density_per_km2"]]


def test_district_population_equals_sum_of_locals_approximately(active):
    """Independent consistency check: Census district population vs. sum of its local municipalities."""
    s = active[active.category == "B"].groupby("parent_code").population_2022.sum()
    d = active[active.category == "C"].set_index("demarcation_code").population_2022
    # metros are not in any district; only compare districts that have locals
    rel = ((d.reindex(s.index) - s) / s).abs()
    assert (rel < 0.02).all(), rel[rel >= 0.02]


def test_area_source_values(active):
    assert set(active.area_source) == {"mm_profile", "derived_sum_of_locals"}
    assert (active[active.category == "C"].area_source == "derived_sum_of_locals").all()


def test_sum_of_areas_plausible_for_south_africa(active):
    total = active[active.category != "C"].area_km2.sum()
    assert 1.18e6 < total < 1.25e6   # SA is 1.22 million km2


def test_disestablished_have_no_population(muni):
    dis = muni[muni.status != "active"]
    assert dis.population_2022.isna().all()


def test_every_active_in_api_list(active):
    from src.api.db import DB_PATH
    if not DB_PATH.exists():
        pytest.skip("DB not built")
    con = sqlite3.connect(DB_PATH)
    codes = {r[0] for r in con.execute("SELECT demarcation_code FROM entities WHERE status='active'")}
    con.close()
    assert codes == set(active.demarcation_code)


def test_every_active_in_api_list_via_http(active):
    from fastapi.testclient import TestClient
    from src.api.db import DB_PATH
    from src.api.main import create_app
    if not DB_PATH.exists():
        pytest.skip("DB not built")
    with TestClient(create_app(DB_PATH, auto_build=False, dist_dir=ROOT / "nodist")) as c:
        j = c.get("/api/municipalities").json()
    assert len(j) == 257
    assert {m["code"] for m in j} == set(active.demarcation_code)


def _logged(missing_log):
    """{(code, metric, year)} present in the missing-data log (any issue type)."""
    out = set()
    for r in missing_log.itertuples():
        m = re.match(r"^(\w+) FY(\d{4})$", str(r.field))
        if m:
            out.add((r.demarcation_code, m.group(1), int(m.group(2))))
    return out


@pytest.mark.parametrize("year", YEARS)
def test_missing_financial_metrics_are_logged_not_dropped(active, fin, missing_log, year):
    have = set(map(tuple, fin[fin.financial_year_end == year][["demarcation_code", "metric"]].values))
    logged = _logged(missing_log)
    unlogged = [(c, m) for c in active.demarcation_code for m in REQUIRED_METRICS
                if (c, m) not in have and (c, m, year) not in logged]
    assert unlogged == [], f"{len(unlogged)} silent gaps FY{year}: {unlogged[:10]}"


def test_missing_log_rows_describe_real_gaps(active, fin, missing_log):
    """A 'missing' row must correspond to no value in financials.csv (no contradictory logging)."""
    have = set(map(tuple, fin[["demarcation_code", "metric", "financial_year_end"]].values))
    bad = []
    for r in missing_log[missing_log.issue.isin(["missing", "zero_reported", "negative_reported"])].itertuples():
        m = re.match(r"^(\w+) FY(\d{4})$", str(r.field))
        if m and (r.demarcation_code, m.group(1), int(m.group(2))) in have:
            bad.append((r.demarcation_code, r.field, r.issue))
    assert bad == []


def test_missing_log_codes_are_active_or_known(muni, missing_log):
    assert missing_log.demarcation_code.isin(muni.demarcation_code).all()
    assert missing_log.columns.tolist() == ["demarcation_code", "name", "dataset", "field", "issue", "detail"]


def test_audit_opinions_cover_all_active_all_years(active, audit, missing_log):
    for y in range(2018, 2026):
        have = set(audit[audit.financial_year_end == y].demarcation_code)
        assert set(active.demarcation_code) <= have, y
    # 'outstanding' opinions must be logged for the model-relevant years
    out = audit[(audit.opinion_code == "outstanding") & audit.demarcation_code.isin(active.demarcation_code)]
    logged = {(r.demarcation_code, int(re.search(r"FY(\d{4})", r.field).group(1)))
              for r in missing_log.itertuples() if r.dataset == "audit_opinions"}
    unlogged = [(r.demarcation_code, r.financial_year_end) for r in out.itertuples()
                if r.financial_year_end >= 2023 and (r.demarcation_code, r.financial_year_end) not in logged]
    assert unlogged == []


def test_financial_values_are_finite_and_correct_sign(fin):
    assert fin.value_rands.notna().all()
    must_pos = ["total_operating_revenue", "total_operating_expenditure", "employee_related_costs",
                "ppe_carrying_value", "repairs_and_maintenance", "consumer_debtors_total", "trade_creditors_total"]
    assert (fin[fin.metric.isin(must_pos)].value_rands > 0).all()
    assert set(fin.financial_year_end) == set(YEARS)


def test_employee_costs_never_exceed_opex_massively(fin):
    w = fin[fin.financial_year_end == MODEL_YEAR].pivot(index="demarcation_code", columns="metric", values="value_rands")
    r = (w.employee_related_costs / w.total_operating_expenditure).dropna()
    assert (r < 1.0).all(), r[r >= 1.0]


def test_bergrivier_and_cape_town_magnitudes(fin):
    g = fin[(fin.financial_year_end == MODEL_YEAR) & (fin.metric == "total_operating_expenditure")].set_index("demarcation_code")
    assert 1e8 < g.at["WC013", "value_rands"] < 1e9
    assert 1e10 < g.at["CPT", "value_rands"] < 1e11


def test_provenance_entries_complete():
    prov = json.loads((ROOT / "data" / "provenance.json").read_text(encoding="utf-8"))
    assert isinstance(prov, list) and len(prov) >= 13
    ds = {p["dataset"] for p in prov}
    for needed in ["municipalities_register", "census_2022_factsheet", "wikipedia_municipality_list",
                   "area_km2_municipal_money", "incexp_v2", "financial_position_v2", "repmaint_v2", "capital_v2",
                   "cflow_v2", "aged_debtor_v2", "aged_creditor_v2", "uifwexp", "audit_opinions"]:
        assert needed in ds, f"no provenance for {needed}"
    assert len(ds) == len(prov), "duplicate dataset names"
    for p in prov:
        if p.get("method") != "derived":      # 'derived_fields' is computed locally: no URL by nature
            assert p.get("url"), p["dataset"]
        assert p.get("retrieved_at"), p["dataset"]
        pd.Timestamp(p["retrieved_at"])           # parseable ISO timestamp
        for k in ("source_name", "publisher", "method", "licence_note", "caveats"):
            assert k in p, (p["dataset"], k)
        assert p["method"] in {"api", "pdf_parse", "html_scrape", "derived"}


def test_provenance_external_sources_have_url_and_timestamp():
    prov = json.loads((ROOT / "data" / "provenance.json").read_text(encoding="utf-8"))
    ext = [p for p in prov if p["method"] != "derived"]
    assert len(ext) == 13 and all(p["url"].startswith("http") and p["retrieved_at"] for p in ext)


def test_provenance_covers_every_metric_cube(fin):
    prov = {p["dataset"] for p in json.loads((ROOT / "data" / "provenance.json").read_text(encoding="utf-8"))}
    assert set(fin.source_cube.unique()) <= prov


def test_reconciliation_report_matches_data(active):
    rep = (ROOT / "data" / "processed" / "reconciliation_report.md").read_text(encoding="utf-8")
    assert "| Total | 292 | 257 | 257 | 0 |" in rep
    assert "**matches** the expected 257 (8 A / 205 B / 44 C)" in rep
