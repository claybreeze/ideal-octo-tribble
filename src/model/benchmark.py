"""build_benchmark: ties peer groups, ratios, scoring and flags together (pure pandas)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from . import peers as _peers
from . import scoring as sc
from .ratio_specs import (FIN_METRICS, MIN_PEER_N, OUTLIER_Z, RED_FLAG_OPINIONS, SPEC_BY_ID, SPECS,
                          UIFW_PCT_OPEX_THRESHOLD)

DEFS_COLS = ["ratio_id", "label", "unit", "formula", "direction", "norm_low", "norm_high", "norm_source",
             "provisional", "family"]
STAFFING_NOTE = " Employee cost is a staffing proxy: there is no public headcount data."


@dataclass
class BenchmarkResult:
    entities: pd.DataFrame
    peer_groups: pd.DataFrame
    ratios: pd.DataFrame
    ratio_defs: pd.DataFrame
    peer_stats: pd.DataFrame
    scores: pd.DataFrame
    flags: pd.DataFrame
    year: Optional[int] = None
    notes: Optional[list] = None


def _year_of(s: pd.Series) -> pd.Series:
    """financial_year_end may be 2025, '2025', or '2025-06-30'."""
    num = pd.to_numeric(s, errors="coerce")
    if num.notna().all():
        return num.astype("Int64")
    return pd.to_numeric(s.astype(str).str[:4], errors="coerce").astype("Int64")


def select_year(financials: pd.DataFrame, active_codes, year=None):
    if year is not None:
        return int(year)
    f = financials.copy()
    if f.empty:
        return None
    f["_y"] = _year_of(f["financial_year_end"])
    f = f[f["demarcation_code"].isin(active_codes) & f["metric"].eq("total_operating_expenditure")
          & pd.to_numeric(f["value_rands"], errors="coerce").notna()]
    if f.empty:
        return None
    cov = f.groupby("_y")["demarcation_code"].nunique() / max(len(active_codes), 1)
    ok = cov[cov >= 0.80]
    return int(ok.index.max()) if len(ok) else int(cov.idxmax())


def _fmt(v, kind):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "no data"
    if kind == "rand":
        return f"R{v:,.0f}"
    if kind == "pct":
        return f"{v:,.1f}%"
    if kind == "days":
        return f"{v:,.0f} days"
    if kind == "months":
        return f"{v:,.1f} months"
    if kind == "km2":
        return f"{v:,.0f} km²"
    if kind == "count":
        return f"{v:,.0f}"
    return f"{v:,.1f}"


def _wide(muni_a: pd.DataFrame, financials: pd.DataFrame, year: int) -> pd.DataFrame:
    f = financials.copy()
    f["_y"] = _year_of(f["financial_year_end"])
    f = f[(f["_y"] == year) & f["metric"].isin(FIN_METRICS)].copy()
    f["value_rands"] = pd.to_numeric(f["value_rands"], errors="coerce")
    if "amount_type" in f.columns:
        # Prefer audited actuals per (municipality, metric) when several amount types exist, but keep
        # metrics whose source has no amount-type dimension at all (e.g. UIFW, amount_type 'n/a').
        f["_aud"] = f["amount_type"].astype(str).str.upper().eq("AUDA")
        f = f.sort_values("_aud", kind="stable")
    f = f.drop_duplicates(["demarcation_code", "metric"], keep="last")
    w = f.pivot(index="demarcation_code", columns="metric", values="value_rands")
    for m in FIN_METRICS:
        if m not in w.columns:
            w[m] = np.nan
    base = muni_a.set_index("demarcation_code")
    for c in ["population_2022", "households_2022", "area_km2", "density_per_km2", "growth_rate_2011_2022",
              "pct_piped_water_2022", "pct_flush_toilet_2022", "pct_refuse_weekly_2022", "pct_electricity_2022"]:
        base[c] = pd.to_numeric(base[c], errors="coerce") if c in base.columns else np.nan
    base["density_per_km2"] = base["density_per_km2"].where(
        base["density_per_km2"] > 0, base["population_2022"] / base["area_km2"].where(base["area_km2"] > 0))
    w = base[[c for c in base.columns if c in {
        "population_2022", "households_2022", "area_km2", "density_per_km2", "growth_rate_2011_2022",
        "pct_piped_water_2022", "pct_flush_toilet_2022", "pct_refuse_weekly_2022", "pct_electricity_2022"}]].join(
        w[FIN_METRICS], how="left")
    w["own_revenue"] = w["property_rates_revenue"] + w["service_charges_revenue"]
    # Circular 71 "Remuneration" = employee-related costs + councillors' remuneration
    w["remuneration"] = w["employee_related_costs"] + w["councillor_remuneration"]
    w["creditor_base"] = (w["total_operating_expenditure"] - w["employee_related_costs"]
                          - w["councillor_remuneration"])
    return w


def _compute_ratios(w: pd.DataFrame, year: int) -> pd.DataFrame:
    rows = []
    for s in SPECS:
        num = w[s.num]
        den = w[s.den] if s.den else None
        for code in w.index:
            n = num.at[code]
            d = den.at[code] if den is not None else None
            if pd.isna(n) or (den is not None and pd.isna(d)):
                rows.append((code, s.ratio_id, np.nan, np.nan if pd.isna(n) else n,
                             None if den is None else d, "missing_input"))
            elif den is None:
                rows.append((code, s.ratio_id, float(n), float(n), np.nan, "ok"))
            elif d == 0:
                rows.append((code, s.ratio_id, np.nan, n, d, "zero_denominator"))
            else:
                rows.append((code, s.ratio_id, float(n) / float(d) * s.mult, n, d, "ok"))
    r = pd.DataFrame(rows, columns=["demarcation_code", "ratio_id", "value", "numerator", "denominator", "status"])
    census = {s.ratio_id for s in SPECS if s.family in ("demand", "service_access")}
    r["year"] = np.where(r["ratio_id"].isin(census), 2022, year)
    return r[["demarcation_code", "ratio_id", "value", "year", "numerator", "denominator", "status"]]


def _defs() -> pd.DataFrame:
    rows = []
    for s in SPECS:
        rows.append(dict(ratio_id=s.ratio_id, label=s.label, unit=s.unit, formula=s.formula,
                         direction=s.direction, norm_low=s.norm_low, norm_high=s.norm_high,
                         norm_source=s.norm_source, provisional=bool(s.provisional), family=s.family))
    rows.append(dict(ratio_id="audit_opinion", label="Audit opinion (AGSA)", unit="category",
                     formula="Latest audit opinion; adverse or disclaimer raises a red flag", direction="context",
                     norm_low=None, norm_high=None, norm_source=None, provisional=False,
                     family="financial_health"))
    return pd.DataFrame(rows, columns=DEFS_COLS)


def build_benchmark(municipalities: pd.DataFrame, financials: pd.DataFrame, audit: pd.DataFrame,
                    year: Optional[int] = None) -> BenchmarkResult:
    muni = municipalities.reset_index(drop=True)
    entities, peer_groups = _peers.build_peer_groups(muni)
    active = entities[entities["peer_group_id"].notna()]
    all_active = entities[entities["status"].astype(str).str.lower().eq("active")] \
        if "status" in entities.columns else entities
    yr = select_year(financials, set(all_active["demarcation_code"]), year)
    notes = []
    if yr is None:
        yr = 0
        notes.append("No financial data available; all financial ratios are missing_input.")
    w = _wide(all_active, financials, yr)
    ratios = _compute_ratios(w, yr)
    defs = _defs()

    gmap = entities.set_index("demarcation_code")["peer_group_id"]
    ratios["peer_group_id"] = ratios["demarcation_code"].map(gmap)
    valid = ratios[(ratios["status"] == "ok") & ratios["value"].notna() & ratios["peer_group_id"].notna()]

    stat_rows, score_rows = [], []
    for (gid, rid), g in valid.groupby(["peer_group_id", "ratio_id"]):
        vals = g["value"].to_numpy(dtype=float)
        q1, med, q3 = sc.quartiles(vals)
        stat_rows.append((gid, rid, len(vals), q1, med, q3, float(vals.min()), float(vals.max())))
        spec = SPEC_BY_ID[rid]
        for code, v in zip(g["demarcation_code"], vals):
            if len(vals) >= MIN_PEER_N:
                pp, z = sc.percentile_position(v, vals), sc.robust_z(v, vals)
            else:
                pp = z = float("nan")
            score_rows.append((code, rid, pp, z, sc.norm_gap(v, spec.norm_low, spec.norm_high)))
    peer_stats = pd.DataFrame(stat_rows, columns=["peer_group_id", "ratio_id", "n", "p25", "median", "p75",
                                                  "min", "max"])
    scores = pd.DataFrame(score_rows, columns=["demarcation_code", "ratio_id", "peer_position", "robust_z",
                                               "norm_gap"])
    flags = _flags(entities, ratios, valid, peer_stats, scores, audit, yr)
    ratios = ratios.drop(columns="peer_group_id")
    return BenchmarkResult(entities=entities, peer_groups=peer_groups, ratios=ratios, ratio_defs=defs,
                           peer_stats=peer_stats, scores=scores, flags=flags, year=yr, notes=notes)


def _flags(entities, ratios, valid, peer_stats, scores, audit, yr) -> pd.DataFrame:
    cols = ["demarcation_code", "ratio_id", "flag_type", "severity", "message", "provisional"]
    out = []
    name = entities.set_index("demarcation_code")["name"].to_dict() if "name" in entities.columns else {}
    glabel = entities.set_index("demarcation_code")["peer_group_label"].to_dict()
    gid = entities.set_index("demarcation_code")["peer_group_id"].to_dict()
    ps = peer_stats.set_index(["peer_group_id", "ratio_id"])
    val = ratios.set_index(["demarcation_code", "ratio_id"])["value"]
    for r in scores.itertuples(index=False):
        spec = SPEC_BY_ID[r.ratio_id]
        v = val.get((r.demarcation_code, r.ratio_id))
        note = STAFFING_NOTE if spec.family == "staffing_proxy" else ""
        if spec.flaggable and not math.isnan(r.robust_z) and abs(r.robust_z) >= OUTLIER_Z:
            med = ps.at[(gid[r.demarcation_code], r.ratio_id), "median"]
            high = r.robust_z > 0
            if med and med > 0 and v is not None and v > 0:
                rel = f"{v / med:.1f}× the peer median of {_fmt(med, spec.fmt)}" if high else \
                      f"only {v / med:.1f}× the peer median of {_fmt(med, spec.fmt)}"
            else:
                rel = f"{'above' if high else 'below'} the peer median of {_fmt(med, spec.fmt)}"
            msg = (f"{spec.short} stands at "
                   f"{_fmt(v, spec.fmt)}, {rel} (robust z = {r.robust_z:+.1f}; provisional peer-outlier "
                   f"threshold |z| ≥ {OUTLIER_Z:g}).{note}")
            out.append((r.demarcation_code, r.ratio_id, "peer_outlier_high" if high else "peer_outlier_low",
                        abs(float(r.robust_z)), msg, True))
        if not math.isnan(r.norm_gap) and r.norm_gap > 0:
            lo, hi = spec.norm_low, spec.norm_high
            below = lo is not None and v < lo
            band = (f"{_fmt(lo, spec.fmt)} to {_fmt(hi, spec.fmt)}" if lo is not None and hi is not None
                    else (f"a minimum of {_fmt(lo, spec.fmt)}" if lo is not None
                          else f"a maximum of {_fmt(hi, spec.fmt)}"))
            unit_gap = {"pct": "percentage points", "days": "days", "months": "months"}.get(spec.fmt, "")
            msg = (f"{spec.short} stands at {_fmt(v, spec.fmt)}, {r.norm_gap:,.1f} {unit_gap} "
                   f"{'below' if below else 'above'} the Treasury norm ({band}). Source: {spec.norm_source.split('. Provisional')[0]}."
                   f"{' Provisional: the public-data version of this ratio differs from the circular formula.' if spec.provisional else ''}"
                   f"{note}")
            out.append((r.demarcation_code, r.ratio_id, "outside_treasury_norm", float(r.norm_gap), msg,
                        bool(spec.provisional)))
    # UIFW: no fixed red-flag threshold. On real data the Treasury uifwexp cube gives a peer median of
    # ~17% of opex (max >180%), consistent with many municipalities reporting cumulative closing balances
    # rather than amounts incurred in the year; the cube does not say which. A fixed % line would flag
    # ~85% of municipalities and is not defensible, so UIFW is judged only relative to peers (peer-outlier
    # logic above) until the basis is confirmed. UIFW_PCT_OPEX_THRESHOLD is retained but unused.
    # audit opinion red flag (latest opinion in or before the model year)
    if audit is not None and len(audit):
        a = audit.copy()
        a["fy_"] = _year_of(a["financial_year_end"])
        a = a[a["fy_"] <= yr] if yr else a
        a = a.sort_values("fy_").drop_duplicates("demarcation_code", keep="last")
        active_codes = set(entities.loc[entities["peer_group_id"].notna(), "demarcation_code"])
        for r in a.itertuples(index=False):
            if r.demarcation_code not in active_codes:
                continue
            lab = str(getattr(r, "opinion_label", "") or "").lower()
            if any(k in lab for k in RED_FLAG_OPINIONS):
                out.append((r.demarcation_code, "audit_opinion", "red_flag", 3.0,
                            f"The Auditor-General's opinion for {int(r.fy_)} was '{r.opinion_label}' "
                            f"(adverse or disclaimer opinions are treated as red flags; severity is a fixed 3.0).",
                            False))
    return pd.DataFrame(out, columns=cols).sort_values("severity", ascending=False, kind="mergesort").reset_index(drop=True)
