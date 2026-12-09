"""context.md section 2.8 rules: continuity, missing != pass, no norm stricter than Circular 71, provisional labels."""
import math

import numpy as np
import pandas as pd
import pytest

from src.model import build_benchmark
from src.model import scoring as sc
from src.model.ratio_specs import MIN_PEER_N, OUTLIER_Z, SPEC_BY_ID, SPECS


# ------------------------------------------------------------------ 1. continuity
PEERS = np.array([1.0, 2.0, 2.5, 4.0, 7.0, 7.0, 9.0, 15.0, 30.0, 31.0])


def test_percentile_monotone_and_no_jumps():
    xs = np.linspace(0, 40, 4001)
    ps = np.array([sc.percentile_position(x, PEERS) for x in xs])
    assert (np.diff(ps) >= -1e-9).all()                       # non-decreasing
    assert ps.min() >= 0 and ps.max() <= 100
    # Lipschitz bound: a tiny step moves position by a tiny amount (no cliff at any data point/tie)
    assert np.abs(np.diff(ps)).max() < 0.5                    # step 0.01 in x -> < 0.5 percentile points


def test_percentile_continuous_at_each_peer_value_and_ties():
    for v in set(PEERS):
        lo = sc.percentile_position(v - 1e-9, PEERS)
        hi = sc.percentile_position(v + 1e-9, PEERS)
        assert abs(hi - lo) < 1e-6, v


def test_percentile_not_banded():
    xs = np.linspace(1, 31, 2000)
    distinct = len({round(sc.percentile_position(x, PEERS), 6) for x in xs})
    assert distinct > 1500     # a banded scheme would give a handful of values


def test_robust_z_linear_and_continuous():
    zs = np.array([sc.robust_z(x, PEERS) for x in np.linspace(0, 40, 801)])
    d = np.diff(zs)
    assert np.allclose(d, d[0])            # exactly linear in the value -> no cliffs
    assert d[0] > 0


def test_norm_gap_continuous_at_band_edges():
    for lo, hi in [(25.0, 40.0), (1.0, None), (None, 30.0)]:
        edges = [e for e in (lo, hi) if e is not None]
        for e in edges:
            a = sc.norm_gap(e - 1e-9, lo, hi)
            b = sc.norm_gap(e + 1e-9, lo, hi)
            assert abs(a - b) < 1e-6      # gap is 0 at the edge and grows smoothly


def test_degenerate_peers_do_not_crash():
    same = [5.0] * 10
    assert sc.robust_z(5.0, same) == 0.0 and math.isnan(sc.robust_z(6.0, same))
    assert sc.percentile_position(5.0, same) == 50.0
    assert math.isnan(sc.percentile_position(float("nan"), PEERS))
    assert math.isnan(sc.robust_z(1.0, []))


def test_end_to_end_small_change_small_effect(muni, fin, audit, bench):
    """Nudge Bergrivier's opex by 0.1% on real data: its position/z move by a tiny amount."""
    f2 = fin.copy()
    mask = (f2.demarcation_code == "WC013") & (f2.metric == "total_operating_expenditure") & \
           (f2.financial_year_end == 2025)
    assert mask.sum() == 1
    f2.loc[mask, "value_rands"] *= 1.001
    b2 = build_benchmark(muni, f2, audit)
    for rid in ("opex_per_capita", "opex_per_household", "opex_per_km2", "employee_cost_pct_opex",
                "cash_coverage_months", "uifw_pct_opex"):
        a = bench.scores[(bench.scores.demarcation_code == "WC013") & (bench.scores.ratio_id == rid)].iloc[0]
        b = b2.scores[(b2.scores.demarcation_code == "WC013") & (b2.scores.ratio_id == rid)].iloc[0]
        assert abs(a.peer_position - b.peer_position) < 1.0, rid
        assert abs(a.robust_z - b.robust_z) < 0.05, rid
        if not math.isnan(a.norm_gap):
            assert abs(a.norm_gap - b.norm_gap) < 0.5, rid


def test_scores_continuous_across_full_sweep_on_real_peers(bench):
    """Sweep a hypothetical value across the real B3-3 opex_per_capita distribution."""
    vals = bench.ratios.merge(bench.entities[["demarcation_code", "peer_group_id"]], on="demarcation_code")
    v = vals[(vals.peer_group_id == "B3-3") & (vals.ratio_id == "opex_per_capita") & (vals.status == "ok")].value.to_numpy()
    xs = np.linspace(v.min() * 0.5, v.max() * 1.5, 5000)
    ps = np.array([sc.percentile_position(x, v) for x in xs])
    assert np.abs(np.diff(ps)).max() < 1.0


# ---------------------------------------------------------- 2. missing input never scored
def test_missing_input_has_no_value_score_or_flag(bench):
    r = bench.ratios
    miss = r[r.status != "ok"]
    assert len(miss) > 0
    assert miss.value.isna().all()                       # never a number (not 0, not 100)
    ok = r[r.status == "ok"]
    assert ok.value.notna().all()
    key = lambda d: set(map(tuple, d[["demarcation_code", "ratio_id"]].values))
    assert key(miss).isdisjoint(key(bench.scores))
    fl = bench.flags[bench.flags.ratio_id != "audit_opinion"]
    assert key(miss).isdisjoint(key(fl))


def test_peer_stats_count_only_valid_values(bench):
    ok = bench.ratios[bench.ratios.status == "ok"].merge(
        bench.entities[["demarcation_code", "peer_group_id"]], on="demarcation_code")
    cnt = ok.groupby(["peer_group_id", "ratio_id"]).size().rename("c").reset_index()
    m = bench.peer_stats.merge(cnt, on=["peer_group_id", "ratio_id"])
    assert len(m) == len(bench.peer_stats) and (m.n == m.c).all()


def test_scored_only_when_enough_peers(bench):
    s = bench.scores.merge(bench.entities[["demarcation_code", "peer_group_id"]], on="demarcation_code") \
        .merge(bench.peer_stats[["peer_group_id", "ratio_id", "n"]], on=["peer_group_id", "ratio_id"])
    small = s[s.n < MIN_PEER_N]
    assert small.peer_position.isna().all() and small.robust_z.isna().all()
    assert s[s.n >= MIN_PEER_N].peer_position.notna().all()


def test_removing_an_input_makes_ratio_missing_not_perfect(muni, fin, audit):
    f2 = fin[~((fin.demarcation_code == "WC013") & (fin.metric == "cash_and_equivalents")
               & (fin.financial_year_end == 2025))]
    b = build_benchmark(muni, f2, audit)
    r = b.ratios[(b.ratios.demarcation_code == "WC013") & (b.ratios.ratio_id == "cash_coverage_months")].iloc[0]
    assert r.status == "missing_input" and pd.isna(r.value)
    assert b.scores[(b.scores.demarcation_code == "WC013") & (b.scores.ratio_id == "cash_coverage_months")].empty
    assert b.flags[(b.flags.demarcation_code == "WC013") & (b.flags.ratio_id == "cash_coverage_months")].empty
    # and peers' stats do not shift weirdly: n reduced by exactly one in WC013's group
    g = b.entities.set_index("demarcation_code").at["WC013", "peer_group_id"]
    before = build_benchmark(muni, fin, audit).peer_stats
    n_b = before[(before.peer_group_id == g) & (before.ratio_id == "cash_coverage_months")].n.iloc[0]
    n_a = b.peer_stats[(b.peer_stats.peer_group_id == g) & (b.peer_stats.ratio_id == "cash_coverage_months")].n.iloc[0]
    assert n_a == n_b - 1


def test_zero_denominator_is_not_scored(muni, fin, audit):
    f2 = fin.copy()
    m = (f2.demarcation_code == "WC013") & (f2.metric == "total_operating_revenue") & (f2.financial_year_end == 2025)
    f2.loc[m, "value_rands"] = 0.0
    b = build_benchmark(muni, f2, audit)
    r = b.ratios[(b.ratios.demarcation_code == "WC013") & (b.ratios.ratio_id == "own_revenue_share")].iloc[0]
    assert r.status == "zero_denominator" and pd.isna(r.value)
    assert b.scores[(b.scores.demarcation_code == "WC013") & (b.scores.ratio_id == "own_revenue_share")].empty


def test_district_without_rates_has_missing_not_zero_debtor_days(bench):
    r = bench.ratios[(bench.ratios.demarcation_code == "DC1")]
    assert (r[r.ratio_id == "debtor_days"].status != "ok").all()
    assert r[r.ratio_id == "debtor_days"].value.isna().all()


def test_missing_is_not_counted_as_pass_in_completeness(bench):
    """Entities with missing ratios must not be reported as complete."""
    c = bench.ratios.groupby("demarcation_code").status.apply(lambda s: (s == "ok").mean())
    assert (c < 1).any() and c.between(0, 1).all()


# ------------------------------------------------- 3. norms never stricter than Circular 71
def test_stated_norm_values_exact():
    s = SPEC_BY_ID
    assert (s["employee_cost_pct_opex"].norm_low, s["employee_cost_pct_opex"].norm_high) == (25.0, 40.0)
    assert (s["rm_pct_ppe"].norm_low, s["rm_pct_ppe"].norm_high) == (8.0, None)
    assert (s["debtor_days"].norm_low, s["debtor_days"].norm_high) == (None, 30.0)
    assert (s["creditor_days"].norm_low, s["creditor_days"].norm_high) == (None, 30.0)
    assert (s["cash_coverage_months"].norm_low, s["cash_coverage_months"].norm_high) == (1.0, None)


def test_only_known_ratios_carry_a_norm():
    with_norm = {x.ratio_id for x in SPECS if x.norm_low is not None or x.norm_high is not None}
    assert with_norm == {"employee_cost_pct_opex", "rm_pct_ppe", "debtor_days", "creditor_days", "cash_coverage_months"}
    for x in SPECS:
        if x.ratio_id in with_norm:
            assert x.norm_source and "Circular 71" in x.norm_source


@pytest.mark.parametrize("rid,value,expect_gap", [
    ("employee_cost_pct_opex", 24.9, 0.1), ("employee_cost_pct_opex", 25.0, 0), ("employee_cost_pct_opex", 32.0, 0),
    ("employee_cost_pct_opex", 40.0, 0), ("employee_cost_pct_opex", 40.5, 0.5),
    ("rm_pct_ppe", 7.5, 0.5), ("rm_pct_ppe", 8.0, 0), ("rm_pct_ppe", 20.0, 0), ("rm_pct_ppe", 150.0, 0),
    ("debtor_days", 29.0, 0), ("debtor_days", 30.0, 0), ("debtor_days", 45.0, 15.0), ("debtor_days", 0.0, 0),
    ("creditor_days", 30.0, 0), ("creditor_days", 31.0, 1.0), ("creditor_days", 1.0, 0),
    ("cash_coverage_months", 0.5, 0.5), ("cash_coverage_months", 1.0, 0),
    ("cash_coverage_months", 3.0, 0), ("cash_coverage_months", 3.1, 0),
    ("cash_coverage_months", 12.0, 0), ("cash_coverage_months", 60.0, 0),    # >3 months is NOT flagged
])
def test_norm_gap_matches_circular(rid, value, expect_gap):
    s = SPEC_BY_ID[rid]
    assert sc.norm_gap(value, s.norm_low, s.norm_high) == pytest.approx(expect_gap)


def test_real_flags_never_stricter_than_circular(bench):
    fl = bench.flags[bench.flags.flag_type == "outside_treasury_norm"]
    assert len(fl) > 0
    val = bench.ratios.set_index(["demarcation_code", "ratio_id"]).value
    lim = {"employee_cost_pct_opex": (25, 40), "rm_pct_ppe": (8, None), "debtor_days": (None, 30),
           "creditor_days": (None, 30), "cash_coverage_months": (1, None)}
    for f in fl.itertuples():
        lo, hi = lim[f.ratio_id]
        v = val[(f.demarcation_code, f.ratio_id)]
        assert (lo is not None and v < lo) or (hi is not None and v > hi), (f.demarcation_code, f.ratio_id, v)


def test_no_cash_flag_above_three_months_on_real_data(bench):
    val = bench.ratios[(bench.ratios.ratio_id == "cash_coverage_months") & (bench.ratios.status == "ok")]
    rich = set(val[val.value > 3].demarcation_code)
    assert len(rich) > 10, "expected many municipalities holding > 3 months cash in real data"
    cash_norm = bench.flags[(bench.flags.ratio_id == "cash_coverage_months") &
                            (bench.flags.flag_type == "outside_treasury_norm")]
    assert not (set(cash_norm.demarcation_code) & rich)
    assert (val[val.demarcation_code.isin(set(cash_norm.demarcation_code))].value < 1).all()


def test_every_municipality_outside_norm_is_flagged_and_vice_versa(bench):
    """Completeness: flags == exactly the ok ratios outside the band."""
    for rid, (lo, hi) in {"employee_cost_pct_opex": (25, 40), "rm_pct_ppe": (8, None), "debtor_days": (None, 30),
                          "creditor_days": (None, 30), "cash_coverage_months": (1, None)}.items():
        r = bench.ratios[(bench.ratios.ratio_id == rid) & (bench.ratios.status == "ok")]
        out = r[((r.value < lo) if lo is not None else False) | ((r.value > hi) if hi is not None else False)]
        f = bench.flags[(bench.flags.ratio_id == rid) & (bench.flags.flag_type == "outside_treasury_norm")]
        assert set(f.demarcation_code) == set(out.demarcation_code), rid


def test_uifw_has_no_fixed_red_flag(bench):
    """Documented decision: UIFW basis unconfirmed -> peer comparison only, no fixed %-of-opex flag."""
    f = bench.flags[bench.flags.ratio_id == "uifw_pct_opex"]
    assert set(f.flag_type) <= {"peer_outlier_high", "peer_outlier_low"}


# ----------------------------------------------------------- 4. provisional labelling
def test_all_peer_outlier_flags_are_provisional_and_say_so(bench):
    f = bench.flags[bench.flags.flag_type.isin(["peer_outlier_high", "peer_outlier_low"])]
    assert len(f) > 100
    assert f.provisional.astype(bool).all()
    assert f.message.str.contains("provisional", case=False).all()
    assert (f.severity >= OUTLIER_Z - 1e-9).all()


def test_norm_flags_provisional_iff_spec_provisional(bench):
    f = bench.flags[bench.flags.flag_type == "outside_treasury_norm"]
    for rid, g in f.groupby("ratio_id"):
        assert g.provisional.astype(bool).all() == SPEC_BY_ID[rid].provisional, rid
    # the Circular-71 formulae that public data cannot reproduce exactly are all provisional
    assert all(SPEC_BY_ID[r].provisional for r in ("rm_pct_ppe", "debtor_days", "creditor_days", "cash_coverage_months"))
    assert not SPEC_BY_ID["employee_cost_pct_opex"].provisional


def test_audit_red_flags_are_fact_based_not_provisional(bench, audit):
    f = bench.flags[bench.flags.flag_type == "red_flag"]
    assert len(f) == 13 and (~f.provisional.astype(bool)).all()
    assert f.message.str.contains("adverse|disclaimer", case=False).all()
    latest = audit[(audit.financial_year_end == 2025)].set_index("demarcation_code").opinion_label
    assert set(f.demarcation_code) <= set(latest[latest.isin(["Adverse opinion", "Disclaimer of opinion"])].index)


def test_ratio_defs_provisional_column_in_db_and_api():
    from fastapi.testclient import TestClient
    from src.api.db import DB_PATH
    from src.api.main import create_app
    from pathlib import Path
    with TestClient(create_app(DB_PATH, auto_build=False, dist_dir=Path("nodist"))) as c:
        defs = {d["ratio_id"]: d for d in c.get("/api/meta").json()["ratio_defs"]}
    for rid in ("rm_pct_ppe", "debtor_days", "creditor_days", "cash_coverage_months"):
        assert defs[rid]["provisional"] is True
    assert defs["employee_cost_pct_opex"]["provisional"] is False


def test_no_composite_index_or_banding_columns(bench):
    assert not {"index", "score", "band", "rating", "maturity"} & set(bench.scores.columns)
    assert not {"index", "band", "rating", "maturity"} & set(bench.ratio_defs.columns)
