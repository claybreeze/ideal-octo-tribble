"""Core unit tests for src.model, run on SYNTHETIC fixtures (never shipped as data)."""
import math
import numpy as np
import pandas as pd
import pytest

from src.model import build_benchmark
from src.model import scoring as sc
from src.model.ratio_specs import FIN_METRICS


def synth(seed=1, n_b3=60, n_b4=40, n_c1=9, n_c2=10, n_a=8, n_b1=10, n_b2=12):
    rng = np.random.default_rng(seed)
    rows = []
    def add(prefix, miif, cat, n, pop_lo, pop_hi):
        for k in range(n):
            pop = float(np.exp(rng.uniform(np.log(pop_lo), np.log(pop_hi))))
            area = float(np.exp(rng.uniform(np.log(200), np.log(8000))))
            rows.append(dict(demarcation_code=f"{prefix}{k:03d}", name=f"{prefix}{k}", province_code="WC",
                             category=cat, miif_category=miif, parent_code="", status="active",
                             population_2011=pop * 0.9, population_2022=pop, growth_rate_2011_2022=rng.normal(1, 1),
                             avg_household_size_2022=3.5, households_2022=pop / 3.5, area_km2=area,
                             density_per_km2=pop / area, pct_piped_water_2022=80.0, pct_flush_toilet_2022=60.0,
                             pct_refuse_weekly_2022=50.0, pct_electricity_2022=90.0))
    add("M", "A", "A", n_a, 1e6, 5e6)
    add("X", "B1", "B", n_b1, 2e5, 8e5)
    add("Y", "B2", "B", n_b2, 1e5, 3e5)
    add("T", "B3", "B", n_b3, 2e4, 1.5e5)
    add("R", "B4", "B", n_b4, 5e3, 6e4)
    add("D", "C1", "C", n_c1, 5e4, 3e5)
    add("E", "C2", "C", n_c2, 1e5, 9e5)
    m = pd.DataFrame(rows)
    fin = []
    for code, pop in zip(m.demarcation_code, m.population_2022):
        for y in (2024, 2025):
            opex = pop * rng.uniform(2000, 6000)
            vals = dict(total_operating_expenditure=opex, total_operating_revenue=opex * 1.05,
                        employee_related_costs=opex * rng.uniform(.2, .45), councillor_remuneration=opex * .01,
                        repairs_and_maintenance=opex * .05, capital_expenditure=opex * .2,
                        ppe_carrying_value=opex * 3, cash_and_equivalents=opex * .15,
                        consumer_debtors_total=opex * .3, trade_creditors_total=opex * .1,
                        service_charges_revenue=opex * .5, property_rates_revenue=opex * .2,
                        transfers_and_subsidies_revenue=opex * .2, uifw_expenditure=opex * .002)
            for k, v in vals.items():
                fin.append(dict(demarcation_code=code, financial_year_end=y, metric=k, value_rands=v,
                                source_cube="x", item_codes="", amount_type="AUDA"))
    audit = pd.DataFrame([dict(demarcation_code=m.demarcation_code[0], financial_year_end=2025, opinion_code="D",
                               opinion_label="Disclaimer of opinion")])
    return m, pd.DataFrame(fin), audit


def test_peer_groups_min_size_and_active_only():
    m, f, a = synth()
    m.loc[0, "status"] = "disestablished"
    r = build_benchmark(m, f, a)
    assert (r.peer_groups["member_count"] >= 8).all()
    assert r.entities.loc[0, "peer_group_id"] is None
    assert r.peer_groups["member_count"].sum() == (m.status == "active").sum()
    assert r.entities["peer_basis"].notna().all()


def test_metros_one_group_and_districts_split():
    m, f, a = synth()
    r = build_benchmark(m, f, a)
    pg = r.peer_groups.set_index("peer_group_id")
    assert list(pg.index[pg.category_scope == "A"]) == ["A-1"]
    assert set(pg.category_scope) >= {"C1", "C2"}


def test_small_tier_is_merged():
    m, f, a = synth(n_b1=3)
    r = build_benchmark(m, f, a)
    assert (r.peer_groups["member_count"] >= 8).all()


def test_determinism():
    m, f, a = synth()
    r1, r2 = build_benchmark(m, f, a), build_benchmark(m, f, a)
    pd.testing.assert_frame_equal(r1.entities, r2.entities)
    pd.testing.assert_frame_equal(r1.scores, r2.scores)


def test_missing_population_assigned_by_miif_only():
    m, f, a = synth()
    code = m[m.miif_category == "B3"].demarcation_code.iloc[0]
    m.loc[m.demarcation_code == code, ["population_2022", "area_km2", "density_per_km2", "households_2022"]] = np.nan
    r = build_benchmark(m, f, a)
    e = r.entities.set_index("demarcation_code").loc[code]
    assert e.peer_group_id is not None and "MIIF category B3 only" in e.peer_basis
    rat = r.ratios.query("demarcation_code==@code and ratio_id=='opex_per_capita'").iloc[0]
    assert rat.status == "missing_input" and math.isnan(rat.value)
    assert not ((r.scores.demarcation_code == code) & (r.scores.ratio_id == "opex_per_capita")).any()


def test_missing_input_excluded_from_stats_and_not_a_pass():
    m, f, a = synth()
    code = m[m.miif_category == "B4"].demarcation_code.iloc[0]
    f = f[~((f.demarcation_code == code) & (f.metric == "employee_related_costs"))]
    r = build_benchmark(m, f, a)
    row = r.ratios.query("demarcation_code==@code and ratio_id=='employee_cost_pct_opex'").iloc[0]
    assert row.status == "missing_input"
    assert not ((r.scores.demarcation_code == code) & (r.scores.ratio_id == "employee_cost_pct_opex")).any()
    assert not ((r.flags.demarcation_code == code) & (r.flags.ratio_id == "employee_cost_pct_opex")).any()


def test_zero_denominator():
    m, f, a = synth()
    code = m.demarcation_code.iloc[20]
    f.loc[(f.demarcation_code == code) & (f.metric == "ppe_carrying_value"), "value_rands"] = 0.0
    r = build_benchmark(m, f, a)
    assert r.ratios.query("demarcation_code==@code and ratio_id=='rm_pct_ppe'").iloc[0].status == "zero_denominator"


def test_default_year_and_override():
    m, f, a = synth()
    assert build_benchmark(m, f, a).year == 2025
    # 2026 sparse (<80%) must not be chosen
    extra = f[(f.demarcation_code == m.demarcation_code[0]) & (f.financial_year_end == 2025)].copy()
    extra["financial_year_end"] = 2026
    assert build_benchmark(m, pd.concat([f, extra]), a).year == 2025
    assert build_benchmark(m, f, a, year=2024).year == 2024


def test_norm_gap_math():
    assert sc.norm_gap(44.0, 25, 40) == pytest.approx(4.0)
    assert sc.norm_gap(20.0, 25, 40) == pytest.approx(5.0)
    assert sc.norm_gap(30.0, 25, 40) == 0.0
    assert sc.norm_gap(6.0, 8, None) == 2.0 and sc.norm_gap(50.0, 8, None) == 0.0
    assert sc.norm_gap(45.0, None, 30) == 15.0
    assert math.isnan(sc.norm_gap(5.0, None, None)) and math.isnan(sc.norm_gap(float("nan"), 1, 3))


def test_no_cliff_continuity():
    peers = list(np.linspace(10, 100, 25))
    xs = np.linspace(5, 105, 2001)
    pp = np.array([sc.percentile_position(x, peers) for x in xs])
    zz = np.array([sc.robust_z(x, peers) for x in xs])
    assert np.all(np.diff(pp) >= -1e-9) and np.diff(pp).max() < 2.0  # no jump bigger than 2 pts per 0.05
    assert np.diff(zz).max() < 0.05
    g = np.array([sc.norm_gap(x, 25, 40) for x in np.linspace(0, 60, 6001)])
    assert np.abs(np.diff(g)).max() <= 0.0101


def test_robust_z_guards():
    assert sc.robust_z(5, [5, 5, 5, 5]) == 0.0
    assert math.isnan(sc.robust_z(6, [5, 5, 5, 5]))
    assert math.isfinite(sc.robust_z(9, [5, 5, 5, 5, 5, 5, 6, 9]))  # IQR 0 -> MAD/std fallback
    assert sc.robust_z(10, [8, 9, 10, 11, 12]) == 0.0


def test_flags_and_provenance():
    m, f, a = synth()
    code = m[m.miif_category == "B3"].demarcation_code.iloc[3]
    f.loc[(f.demarcation_code == code) & (f.metric == "employee_related_costs"), "value_rands"] *= 5
    r = build_benchmark(m, f, a)
    fl = r.flags
    hit = fl[(fl.demarcation_code == code) & (fl.ratio_id == "employee_cost_per_capita")]
    assert (hit.flag_type == "peer_outlier_high").all() and len(hit) == 1
    assert hit.provisional.all() and "staffing proxy" in hit.message.iloc[0]
    assert ((fl.flag_type == "outside_treasury_norm") & (fl.ratio_id == "employee_cost_pct_opex")).any()
    assert ((fl.demarcation_code == m.demarcation_code[0]) & (fl.ratio_id == "audit_opinion")).any()
    assert set(r.ratio_defs.columns) >= {"ratio_id", "norm_source", "provisional", "family"}
    assert (fl.severity >= 0).all()


def test_result_schema():
    m, f, a = synth()
    r = build_benchmark(m, f, a)
    assert list(r.peer_stats.columns) == ["peer_group_id", "ratio_id", "n", "p25", "median", "p75", "min", "max"]
    assert list(r.scores.columns) == ["demarcation_code", "ratio_id", "peer_position", "robust_z", "norm_gap"]
    assert {"demarcation_code", "ratio_id", "value", "year", "numerator", "denominator", "status"} == set(r.ratios.columns)
    assert r.scores.peer_position.dropna().between(0, 100).all()
