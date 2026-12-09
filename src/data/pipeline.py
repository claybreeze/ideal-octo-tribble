"""End-to-end ingestion: ``python -m src.data.pipeline [--refresh]``.

Outputs (see docs/contracts.md section 2):
    data/processed/municipalities.csv
    data/processed/financials.csv
    data/processed/audit_opinions.csv
    data/processed/missing_data_log.csv
    data/provenance.json
plus two supporting files:
    data/processed/source_crosscheck.csv        (per-entity cross-source values, used by reconcile)
    data/processed/financial_sanity_checks.csv  (automatic plausibility checks on the financials)

Nothing is invented: a value that cannot be sourced is left null and logged.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import area as area_mod
from . import config, names, statssa, treasury
from .http import Fetcher, utcnow_iso

MUNI_COLUMNS = [
    "demarcation_code", "name", "province_code", "category", "miif_category", "parent_code", "status",
    "population_2011", "population_2022", "growth_rate_2011_2022", "avg_household_size_2022", "households_2022",
    "area_km2", "area_source", "density_per_km2",
    "pct_piped_water_2022", "pct_flush_toilet_2022", "pct_refuse_weekly_2022", "pct_electricity_2022",
    "data_flags",
]
FIN_COLUMNS = ["demarcation_code", "financial_year_end", "metric", "value_rands", "source_cube", "item_codes", "amount_type"]
LOG_COLUMNS = ["demarcation_code", "name", "dataset", "field", "issue", "detail"]


def pct_diff(a: float | None, b: float | None) -> float | None:
    """Relative difference |a-b| / max(|a|,|b|) (None if either missing/zero)."""
    if a is None or b is None or pd.isna(a) or pd.isna(b):
        return None
    m = max(abs(a), abs(b))
    return None if m == 0 else abs(a - b) / m


# --------------------------------------------------------------------------
# Pure assembly functions
# --------------------------------------------------------------------------


def determine_status(register: pd.DataFrame, wiki_current_codes: set[str], census_codes: set[str]) -> pd.Series:
    """'active' for entities in the current-municipality list, else 'disestablished'.

    Primary evidence: Wikipedia's current list (expected 257).  If it is unavailable the Stats SA
    2022 fact sheet row set is used instead.  Disagreements are reported by reconcile.
    """
    basis = wiki_current_codes if wiki_current_codes else census_codes
    return register["demarcation_code"].map(lambda c: "active" if c in basis else "disestablished")


def build_census_frame(census: pd.DataFrame, register: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Attach Treasury codes to census rows. Locals use the printed code, metros/districts match by name."""
    reg_ac = register[register.category.isin(["A", "C"])]
    name_rows = census[census["level"] == "metro_or_district"]
    mapping, diags = names.match_names(name_rows["name"].tolist(), dict(zip(reg_ac.demarcation_code, reg_ac.name)))
    c = census[census["level"].isin(["local", "metro_or_district"])].copy()
    c["demarcation_code"] = [
        r["code"] if r["level"] == "local" else mapping.get(r["name"]) for _, r in c.iterrows()
    ]
    return c, diags


def sum_district_areas(munis: pd.DataFrame) -> pd.DataFrame:
    """District km2 = sum of member locals' km2 (parent_code == district code, status active).

    Returns a frame ``demarcation_code, area_km2_sum, n_members, n_missing``.  A district with any
    member lacking an area gets ``area_km2_sum = NaN`` (a partial sum would be silently wrong).
    """
    locals_ = munis[(munis.category == "B") & (munis.status == "active")]
    g = locals_.groupby("parent_code")
    out = pd.DataFrame({
        "area_km2_sum": g["area_km2"].sum(min_count=1),
        "n_members": g.size(),
        "n_missing": g["area_km2"].apply(lambda s: int(s.isna().sum())),
    })
    out.loc[out.n_missing > 0, "area_km2_sum"] = np.nan
    return out.rename_axis("demarcation_code").reset_index()


def metric_rows(spec: treasury.MetricSpec, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Cells -> (financial rows, issues) after plausibility rules. Pure."""
    vals = treasury.rows_to_values(rows, spec)
    out, issues = [], []
    for (code, year), v in sorted(vals.items()):
        value, issue = treasury.apply_plausibility(spec, v["value"])
        if issue:
            issues.append({"code": code, "year": year, "metric": spec.metric, "issue": issue, "raw": v["value"]})
        if value is not None:
            out.append({
                "demarcation_code": code, "financial_year_end": year, "metric": spec.metric,
                "value_rands": round(value, 2), "source_cube": spec.cube, "item_codes": v["item_codes"],
                "amount_type": "AUDA" if any(k == "amount_type.code" for k, _ in spec.extra_cut) else "n/a",
            })
    return out, issues


def run_sanity_checks(fin: pd.DataFrame, exp_lines: pd.DataFrame | None = None) -> list[dict]:
    """Automatic plausibility checks. Returns a list of ``{check, code, year, status, detail}``."""
    res: list[dict] = []
    piv = fin.pivot_table(index=["demarcation_code", "financial_year_end"], columns="metric",
                          values="value_rands", aggfunc="first")

    def rng(code: str, lo: float, hi: float, label: str):
        for (c, y), row in piv.iterrows():
            if c != code:
                continue
            v = row.get("total_operating_expenditure")
            if v is None or pd.isna(v):
                res.append({"check": label, "code": c, "year": y, "status": "no_data", "detail": ""})
            else:
                ok = lo <= v <= hi
                res.append({"check": label, "code": c, "year": y, "status": "pass" if ok else "FAIL",
                            "detail": f"opex={v:,.0f} expected {lo:,.0f}..{hi:,.0f}"})

    rng("WC013", 1e8, 1e9, "bergrivier_opex_hundreds_of_millions")
    rng("CPT", 1e10, 1e11, "cape_town_opex_tens_of_billions")

    # opex < revenue*5 and R&M < opex etc.: generic ratio sanity
    for (c, y), row in piv.iterrows():
        opex, ec = row.get("total_operating_expenditure"), row.get("employee_related_costs")
        if pd.notna(opex) and pd.notna(ec) and ec > opex:
            res.append({"check": "employee_costs_le_opex", "code": c, "year": y, "status": "FAIL",
                        "detail": f"employee {ec:,.0f} > opex {opex:,.0f}"})
        rev = row.get("total_operating_revenue")
        if pd.notna(opex) and pd.notna(rev) and not (0.2 <= opex / rev <= 5):
            res.append({"check": "opex_to_revenue_ratio_extreme", "code": c, "year": y, "status": "WARN",
                        "detail": f"opex/revenue={opex / rev:.2f}"})
    if exp_lines is not None and not exp_lines.empty:
        for (c, y), g in exp_lines.groupby(["demarcation_code", "financial_year_end"]):
            tot = g.loc[g["item_code"] == "4400", "v"].sum()
            parts = g.loc[g["item_code"] != "4400", "v"].sum()
            d = pct_diff(tot, parts)
            if d is not None and d > 0.02:
                res.append({"check": "opex_total_vs_sum_of_lines", "code": c, "year": y, "status": "WARN",
                            "detail": f"total(4400)={tot:,.0f} sum(lines)={parts:,.0f} diff={d:.1%}"})
    return res


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------


def log_row(code, name, dataset, field, issue, detail="") -> dict:
    return {"demarcation_code": code, "name": name, "dataset": dataset, "field": field, "issue": issue, "detail": detail}


def main(refresh: bool = False, raw_dir: Path | None = None, out_dir: Path | None = None) -> dict:
    out_dir = Path(out_dir) if out_dir else config.PROCESSED_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    f = Fetcher(refresh=refresh, raw_dir=raw_dir)
    prov: list[dict] = []
    retrieved = {}

    def say(msg: str):
        print(f"[pipeline] {msg}", flush=True)

    # ---- 1. Treasury register ------------------------------------------------------------
    say("Treasury municipalities register ...")
    register, reg_ts = treasury.fetch_register(f)
    reg_model = treasury.fetch_model(f, "municipalities")
    cat_counts = register.category.value_counts().to_dict()
    say(f"  register: {len(register)} entities {cat_counts}")
    prov.append({
        "dataset": "municipalities_register", "source_name": "Municipal Money - municipalities cube",
        "url": treasury.cube_url("municipalities", "facts"), "publisher": "National Treasury (Municipal Money / OpenUp)",
        "retrieved_at": reg_ts, "source_last_updated": reg_model["payload"]["model"].get("last_updated"),
        "method": "api",
        "licence_note": "National Treasury open data; see municipaldata.treasury.gov.za for terms of use / attribution.",
        "caveats": "The cube's measure named 'area' is POPULATION (column population), not km2 - renamed treasury_population "
                   "and used only for cross-checks. Register holds 292 entities incl. 35 disestablished local municipalities "
                   "(no status field in source; status derived from the current-municipality list).",
    })

    # ---- 2. Stats SA census ----------------------------------------------------------------
    say("Stats SA Census 2022 municipal fact sheet ...")
    pdf_path = (Path(raw_dir) if raw_dir else config.RAW_DIR) / config.CENSUS_PDF_NAME
    pdf_meta = f.download_file(config.CENSUS_PDF_URL, pdf_path)
    texts = statssa.extract_page_texts(pdf_path)
    census_raw, census_diag = statssa.parse_factsheet(texts)
    census, name_diags = build_census_frame(census_raw, register)
    unmatched = [d for d in name_diags if d["code"] is None]
    say(f"  census rows: {census_raw.level.value_counts().to_dict()}; unmatched names: {[d['census_name'] for d in unmatched]}")
    # hard validation against the known Bergrivier values
    b = census_raw[census_raw.code == "WC013"].iloc[0]
    if not (b.population_2011 == 61897 and b.population_2022 == 70276 and abs(b.growth_2011_2022 - 1.2) < 1e-9):
        raise ValueError(f"Census parse validation failed for Bergrivier: {b.to_dict()}")
    prov.append({
        "dataset": "census_2022_factsheet", "source_name": "Census 2022 Municipal Fact Sheet (Report 03-01-82)",
        "url": config.CENSUS_PDF_URL, "publisher": "Statistics South Africa", "retrieved_at": pdf_meta["fetched_at"],
        "source_last_updated": None, "method": "pdf_parse",
        "licence_note": "Stats SA publication - cite Statistics South Africa, Census 2022; confirm re-use terms on statssa.gov.za.",
        "caveats": "Figures are on 2022 (MDB 2018/2021) boundaries. Population 2011 is re-based to those boundaries. Growth is "
                   "exponential % p.a. as published (not recomputed). Households are not published: households_2022 = "
                   "population_2022 / avg_household_size_2022 (derived; avg size is rounded to 1 decimal so households carry "
                   "up to ~1.5% rounding error). Metros/districts matched to Treasury codes by name "
                   f"({len(name_diags) - len(unmatched)}/{len(name_diags)} matched). Pages parsed: "
                   f"{sorted(census_diag['pages'])}.",
    })

    # ---- 3. Wikipedia (status + cross-check) ---------------------------------------------------
    say("Wikipedia municipality list ...")
    try:
        wiki, wiki_ts = area_mod.fetch_wikipedia(f)
        wiki_cur, wiki_dis = wiki["current"], wiki["dissolved"]
    except Exception as exc:  # noqa: BLE001
        say(f"  WARNING Wikipedia fetch failed: {exc}")
        wiki_cur = pd.DataFrame(columns=["code", "wiki_name", "wiki_area_km2", "wiki_population_2022", "wiki_group"])
        wiki_dis, wiki_ts = pd.DataFrame(), None
    say(f"  wikipedia current: {len(wiki_cur)} ({wiki_cur.wiki_group.value_counts().to_dict() if len(wiki_cur) else {}})")
    if wiki_ts:
        prov.append({
            "dataset": "wikipedia_municipality_list", "source_name": "Wikipedia - List of municipalities in South Africa",
            "url": config.WIKI_API_URL, "publisher": "Wikipedia contributors", "retrieved_at": wiki_ts,
            "source_last_updated": None, "method": "html_scrape", "licence_note": "CC BY-SA 4.0 (Wikipedia).",
            "caveats": "Secondary source. Used (a) to define the 257 current municipalities, (b) as cross-check for area and "
                       "Census 2022 population (>2% differences flagged), (c) as area fallback if the Municipal Money page fails.",
        })

    census_codes = set(census.demarcation_code.dropna())
    register["status"] = determine_status(register, set(wiki_cur.code), census_codes)

    # ---- 4. Municipal Money area ---------------------------------------------------------------
    say("Municipal Money profile pages (area) ...")
    active_ab = register[(register.status == "active") & register.category.isin(["A", "B"])]
    targets = list(zip(active_ab.demarcation_code, active_ab.category))
    mm = area_mod.fetch_mm_geographies(f, targets)
    mm_fail = {c: r["error"] for c, r in mm.items() if r["payload"] is None}
    say(f"  fetched {len(mm) - len(mm_fail)}/{len(mm)} profile pages; failures: {len(mm_fail)}")
    mm_ts = max((r["fetched_at"] for r in mm.values() if r["fetched_at"]), default=None)
    prov.append({
        "dataset": "area_km2_municipal_money", "source_name": "Municipal Money municipality profile pages (embedded geography JSON)",
        "url": f"{config.MM_PROFILE_BASE}/<geo_level>-<CODE>/ (redirects to canonical slug)",
        "publisher": "National Treasury / OpenUp (Municipal Money); boundaries from the Municipal Demarcation Board",
        "retrieved_at": mm_ts, "source_last_updated": None, "method": "html_scrape",
        "licence_note": "National Treasury open data; see municipalmoney.gov.za for terms.",
        "caveats": "square_kms read from the page's OWN geography object (not its ancestors'). Profile-page district square_kms are "
                   "known to be wrong (West Coast shows 3,130 km2 vs ~31,000) so district area is NOT taken from the page.",
    })

    # ---- 5. Assemble municipalities ----------------------------------------------------------------
    m = register.drop(columns=["treasury_population"]).copy()
    ccols = ["demarcation_code", "population_2011", "population_2022", "growth_2011_2022", "avg_hh_size_2022",
             "pct_piped_water_2022", "pct_flush_toilet_2022", "pct_refuse_weekly_2022", "pct_electricity_2022"]
    m = m.merge(census[ccols].drop_duplicates("demarcation_code"), on="demarcation_code", how="left")
    m = m.rename(columns={"growth_2011_2022": "growth_rate_2011_2022", "avg_hh_size_2022": "avg_household_size_2022"})
    m["households_2022"] = (m.population_2022 / m.avg_household_size_2022).round(1)

    m["area_km2"] = np.nan
    m["area_source"] = ""
    wiki_area = dict(zip(wiki_cur.code, wiki_cur.wiki_area_km2))
    for i, r in m.iterrows():
        if r.status != "active" or r.category == "C":
            continue
        g = mm.get(r.demarcation_code, {}).get("payload")
        sq = g.get("square_kms") if g else None
        if sq is not None and sq > 0:
            m.at[i, "area_km2"], m.at[i, "area_source"] = round(float(sq), 2), "mm_profile"
        elif r.demarcation_code in wiki_area:
            m.at[i, "area_km2"], m.at[i, "area_source"] = float(wiki_area[r.demarcation_code]), "wikipedia_fallback"
    dsum = sum_district_areas(m)
    for _, d in dsum.iterrows():
        idx = m.index[(m.demarcation_code == d.demarcation_code) & (m.category == "C") & (m.status == "active")]
        if len(idx) and pd.notna(d.area_km2_sum):
            m.loc[idx, "area_km2"] = round(float(d.area_km2_sum), 2)
            m.loc[idx, "area_source"] = "derived_sum_of_locals"
    m["density_per_km2"] = (m.population_2022 / m.area_km2).round(2)

    # ---- 6. Cross-checks and flags --------------------------------------------------------------------
    wiki_pop = dict(zip(wiki_cur.code, wiki_cur.wiki_population_2022))
    tpop = dict(zip(register.demarcation_code, register.treasury_population))
    xc = pd.DataFrame({"demarcation_code": m.demarcation_code, "name": m.name, "category": m.category, "status": m.status})
    xc["in_wikipedia_current"] = xc.demarcation_code.isin(set(wiki_cur.code))
    xc["in_census_factsheet"] = xc.demarcation_code.isin(census_codes)
    xc["census_population_2022"] = m.population_2022
    xc["wiki_population_2022"] = xc.demarcation_code.map(wiki_pop)
    xc["treasury_population"] = xc.demarcation_code.map(tpop)
    xc["area_km2"] = m.area_km2
    xc["area_source"] = m.area_source
    xc["mm_square_kms"] = xc.demarcation_code.map(lambda c: (mm.get(c, {}).get("payload") or {}).get("square_kms"))
    xc["wiki_area_km2"] = xc.demarcation_code.map(wiki_area)
    xc["area_diff_pct_wiki"] = [pct_diff(a, b) for a, b in zip(xc.area_km2, xc.wiki_area_km2)]
    xc["pop_diff_pct_wiki"] = [pct_diff(a, b) for a, b in zip(xc.census_population_2022, xc.wiki_population_2022)]
    xc["pop_diff_pct_treasury"] = [pct_diff(a, b) for a, b in zip(xc.census_population_2022, xc.treasury_population)]

    log: list[dict] = []
    flags: dict[str, list[str]] = {c: [] for c in m.demarcation_code}
    tol = config.MISMATCH_TOLERANCE
    for i, r in m.iterrows():
        code, nm = r.demarcation_code, r["name"]
        x = xc.iloc[i]
        if r.status != "active":
            flags[code].append("disestablished")
            continue
        if pd.isna(r.population_2022):
            flags[code].append("missing_census")
            log.append(log_row(code, nm, "census", "population_2011;population_2022;growth;households;services", "missing",
                               "not found in Stats SA Census 2022 fact sheet"))
        else:
            for fld in ("avg_household_size_2022", "pct_piped_water_2022", "pct_flush_toilet_2022", "pct_refuse_weekly_2022",
                        "pct_electricity_2022", "growth_rate_2011_2022", "population_2011"):
                if pd.isna(r[fld]):
                    log.append(log_row(code, nm, "census", fld, "missing", "no value in fact sheet"))
        if pd.isna(r.area_km2):
            flags[code].append("missing_area")
            why = mm_fail.get(code) or ("district area needs every member local's area" if r.category == "C" else "no source")
            log.append(log_row(code, nm, "area", "area_km2", "missing", str(why)))
        else:
            if r.area_source == "wikipedia_fallback":
                log.append(log_row(code, nm, "area", "area_km2", "fallback_used",
                                   f"Municipal Money page failed ({mm_fail.get(code)}); Wikipedia km2 used"))
            d = x.area_diff_pct_wiki
            if d is not None and not pd.isna(d) and d > tol:
                flags[code].append("area_mismatch_wiki")
                log.append(log_row(code, nm, "area", "area_km2", "mismatch_wikipedia",
                                   f"{r.area_source}={r.area_km2:,.2f} km2 vs wikipedia={x.wiki_area_km2:,.1f} km2 (diff {d:.1%})"))
        d = x.pop_diff_pct_wiki
        if d is not None and not pd.isna(d) and d > tol:
            flags[code].append("pop_mismatch_wiki")
            log.append(log_row(code, nm, "census", "population_2022", "mismatch_wikipedia",
                               f"census={x.census_population_2022:,.0f} vs wikipedia={x.wiki_population_2022:,.0f} (diff {d:.1%})"))
        d = x.pop_diff_pct_treasury
        if d is not None and not pd.isna(d) and d > tol:
            flags[code].append("pop_mismatch_treasury")
            log.append(log_row(code, nm, "census", "population_2022", "mismatch_treasury",
                               f"census={x.census_population_2022:,.0f} vs treasury register={x.treasury_population:,.0f} (diff {d:.1%})"))
        if not r.miif_category:
            log.append(log_row(code, nm, "municipalities", "miif_category", "missing", "blank in Treasury register"))
        if not r.parent_code:
            log.append(log_row(code, nm, "municipalities", "parent_code", "missing", "blank in Treasury register"))

    # ---- 7. Financials -------------------------------------------------------------------------------------
    say("Treasury financial cubes ...")
    fin_rows: list[dict] = []
    issues: list[dict] = []
    cube_ts: dict[str, str] = {}
    cube_model_updated: dict[str, str] = {}
    raw_cells: dict[str, list[dict]] = {}
    for spec in treasury.METRIC_SPECS:
        cells, ts = treasury.fetch_metric(f, spec)
        raw_cells[spec.metric] = cells
        cube_ts[spec.cube] = max(ts, cube_ts.get(spec.cube, ""))
        if spec.cube not in cube_model_updated:
            cube_model_updated[spec.cube] = treasury.fetch_model(f, spec.cube)["payload"]["model"].get("last_updated")
        rows, iss = metric_rows(spec, cells)
        if spec.metric == "capital_expenditure":
            rows, iss = _capex_with_fallback(f, spec, cells, rows, iss, cube_ts, cube_model_updated)
        fin_rows += rows
        issues += iss
        say(f"  {spec.metric:34s} {spec.cube:22s} rows={len(rows)} nulled={len(iss)}")
    fin = pd.DataFrame(fin_rows, columns=FIN_COLUMNS).sort_values(["demarcation_code", "financial_year_end", "metric"])

    # sanity checks (incl. sum of expenditure lines vs total)
    exp_spec = treasury.SPEC_BY_METRIC["total_operating_expenditure"]
    lines_cells, _ = treasury.fetch_metric(f, exp_spec, codes_override=treasury.INCEXP_EXPENDITURE_LINES + ("4400",))
    exp_lines = pd.DataFrame([{"demarcation_code": c["demarcation.code"], "financial_year_end": c["financial_year_end.year"],
                               "item_code": c["item.code"], "v": c["amount.sum"] or 0.0} for c in lines_cells])
    checks = run_sanity_checks(fin, exp_lines)
    chk = pd.DataFrame(checks, columns=["check", "code", "year", "status", "detail"])
    chk.to_csv(out_dir / "financial_sanity_checks.csv", index=False)
    fails = chk[chk.status == "FAIL"] if len(chk) else chk
    say(f"  sanity checks: {len(chk)} rows, {len(fails)} FAIL")
    if len(fails):
        print(fails.to_string(), file=sys.stderr)

    for cube in sorted(cube_ts):
        specs = [s for s in treasury.METRIC_SPECS if s.cube == cube]
        prov.append({
            "dataset": cube, "source_name": f"Municipal Money - {cube} cube (audited annual actuals)",
            "url": treasury.cube_url(cube, "aggregate"), "publisher": "National Treasury (Municipal Money / OpenUp)",
            "retrieved_at": cube_ts[cube], "source_last_updated": cube_model_updated.get(cube), "method": "api",
            "licence_note": "National Treasury open data; see municipaldata.treasury.gov.za for terms of use / attribution.",
            "caveats": "amount_type=AUDA, period_length=year; FY = year the financial year ENDS (FY2025 = year to 30 Jun 2025). "
                       "Specific item codes only (summing all items double counts subtotals): "
                       + "; ".join(f"{s.metric}={s.item_codes}" for s in specs)
                       + ". Reported zero/negative values for must-be-positive metrics are nulled and logged. "
                       + _cube_caveat(cube),
        })

    # ---- 8. Audit opinions -----------------------------------------------------------------------------------
    say("Audit opinions ...")
    cells, ts = treasury.fetch_audit_opinions(f)
    audit = treasury.parse_audit_opinions(cells)
    audit_model = treasury.fetch_model(f, "audit_opinions")["payload"]["model"].get("last_updated")
    prov.append({
        "dataset": "audit_opinions", "source_name": "Municipal Money - audit_opinions cube",
        "url": treasury.cube_url("audit_opinions", "facts"), "publisher": "National Treasury (source: Auditor-General audit reports)",
        "retrieved_at": ts, "source_last_updated": audit_model, "method": "api",
        "licence_note": "National Treasury open data; see municipaldata.treasury.gov.za for terms of use / attribution.",
        "caveats": f"FY {config.AUDIT_YEARS[0]}-{config.AUDIT_YEARS[-1]}. opinion_code 'outstanding' = audit report not yet received/published at "
                   "retrieval time. One opinion per (municipality, FY).",
    })
    dup = audit.duplicated(["demarcation_code", "financial_year_end"], keep=False)
    if dup.any():
        say(f"  WARNING {dup.sum()} duplicate audit rows")

    # ---- 9. Financial coverage -> flags + missing log (active only) ----------------------------------------------
    metrics_all = [s.metric for s in treasury.METRIC_SPECS]
    have = fin.groupby(["demarcation_code", "financial_year_end"])["metric"].apply(set).to_dict()
    issue_idx = {(i["code"], i["year"], i["metric"]): i for i in issues}
    name_of = dict(zip(m.demarcation_code, m["name"]))
    for _, r in m[m.status == "active"].iterrows():
        code = r.demarcation_code
        yrs_any = [y for y in config.FINANCIAL_YEARS if have.get((code, y))]
        if not yrs_any:
            flags[code].append("no_audited_financials")
        for y in config.FINANCIAL_YEARS:
            got = have.get((code, y), set())
            if not got:
                log.append(log_row(code, name_of[code], "financials", f"all_metrics FY{y}", "missing",
                                   "no audited (AUDA) annual data for any required metric"))
                continue
            for metric in metrics_all:
                if metric in got:
                    continue
                if metric == "capital_transfers_revenue":
                    continue  # extra, optional metric
                it = issue_idx.get((code, y, metric))
                if it:
                    log.append(log_row(code, name_of[code], "financials", f"{metric} FY{y}", it["issue"],
                                       f"source reported {it['raw']}; treated as missing"))
                else:
                    log.append(log_row(code, name_of[code], "financials", f"{metric} FY{y}", "missing", "no row in source cube"))
        for y in config.FINANCIAL_YEARS:
            a = audit[(audit.demarcation_code == code) & (audit.financial_year_end == y)]
            if a.empty:
                log.append(log_row(code, name_of[code], "audit_opinions", f"audit_opinion FY{y}", "missing", "no opinion row in cube"))
            elif a.iloc[0].opinion_code == "outstanding":
                log.append(log_row(code, name_of[code], "audit_opinions", f"audit_opinion FY{y}", "outstanding",
                                   "audit outcome not yet published"))
    # extreme opex/revenue ratios: value kept (not nulled) but flagged as suspect for the modeller
    status_of = dict(zip(m.demarcation_code, m.status))
    if len(chk):
        for _, r in chk[chk.check == "opex_to_revenue_ratio_extreme"].iterrows():
            if status_of.get(r.code) == "active":
                log.append(log_row(r.code, name_of[r.code], "financials", f"total_operating_revenue FY{r.year}", "suspect_value",
                                   f"{r.detail}; revenue/expenditure/PPE look inconsistent (probable bad return); value retained"))
    capex_fb = fin[(fin.metric == "capital_expenditure") & (fin.source_cube == "cflow_v2")]
    for _, r in capex_fb.iterrows():
        if status_of.get(r.demarcation_code) == "active":
            log.append(log_row(r.demarcation_code, name_of[r.demarcation_code], "financials",
                               f"capital_expenditure FY{r.financial_year_end}", "fallback_used",
                               "capital_v2 audited figure ~0 (corrupt); cash-flow 'payments for capital assets' (cflow_v2 0310) used"))

    # ---- 10. Write outputs ------------------------------------------------------------------------------------------
    m["data_flags"] = m.demarcation_code.map(lambda c: ";".join(dict.fromkeys(flags[c])))
    out_m = m[MUNI_COLUMNS].copy()
    for c in ("population_2011", "population_2022"):
        out_m[c] = out_m[c].round().astype("Int64")
    out_m.to_csv(out_dir / "municipalities.csv", index=False)
    fin.to_csv(out_dir / "financials.csv", index=False)
    audit.to_csv(out_dir / "audit_opinions.csv", index=False)
    logdf = pd.DataFrame(log, columns=LOG_COLUMNS).sort_values(["demarcation_code", "dataset", "field"])
    logdf.to_csv(out_dir / "missing_data_log.csv", index=False)
    xc.to_csv(out_dir / "source_crosscheck.csv", index=False)
    pd.DataFrame(name_diags).to_csv(out_dir / "census_name_matches.csv", index=False)
    prov.append({
        "dataset": "derived_fields", "source_name": "Derived fields computed in src/data/pipeline.py", "url": "", "publisher": "Mubesko build team",
        "retrieved_at": utcnow_iso(), "source_last_updated": None, "method": "derived", "licence_note": "n/a",
        "caveats": "households_2022 = population_2022 / avg_household_size_2022; density_per_km2 = population_2022 / area_km2; "
                   "district area_km2 = sum of active member locals (derived_sum_of_locals; null if any member lacks area). "
                   "Staff headcount, organogram/vacancies, network length (km) and asset-register CRC are NOT in public data; "
                   "employee_related_costs is only a proxy for staffing.",
    })
    (config.DATA_DIR / "provenance.json").write_text(json.dumps(prov, indent=2, default=str), encoding="utf-8")
    say(f"wrote municipalities={len(out_m)} financials={len(fin)} audit={len(audit)} missing_log={len(logdf)}")
    return {"municipalities": out_m, "financials": fin, "audit": audit, "log": logdf}


def _cube_caveat(cube: str) -> str:
    return {
        "incexp_v2": "Total revenue (2900) excludes capital transfers; capital_transfers_revenue (4600+4700) is an extra metric.",
        "financial_position_v2": "Row labels of totals (0190/0310/0320...) are offset from the data in the source; only 0120 and 0230 are used.",
        "repmaint_v2": "No total row in cube; total R&M = sum of 6001-6004 (ties to capital_v2 REPAIR_MNT). Most municipalities report "
                       "only some cost types (typically contracted services 6003), so R&M is often understated vs the true total "
                       "(median R&M/PPE ~2%); item_codes shows which components were present.",
        "capital_v2": "capex = NEW+RENEWAL+UPGRADING. AUDA figures for some municipality-years are corrupt (~R0); cash-flow "
                      "payments for capital assets (cflow_v2 0310) used as flagged fallback when primary < 1% of it.",
        "cflow_v2": "Used only as capex fallback (item 0310 'Capital assets' payments, sign flipped).",
        "aged_debtor_v2": "Item 2000 with blank customer_group is the gross total; customer_group splits re-state the same total.",
        "aged_creditor_v2": "Total of all creditor categories (item 1000), not only 'Trade Creditors' (0700); some municipalities report "
                            "zero/negative totals (treated as missing).",
        "uifwexp": "Sum of unauthorised+irregular+fruitless/wasteful as published; null only if all three are null. No amount_type dimension.",
    }.get(cube, "")


def _capex_with_fallback(f, spec, cells, rows, issues, cube_ts, cube_model_updated):
    """Apply cash-flow fallback to capital_expenditure rows. Returns (rows, issues)."""
    fb_spec = treasury.CAPEX_FALLBACK
    fb_cells, ts = treasury.fetch_metric(f, fb_spec)
    cube_ts["cflow_v2"] = max(ts, cube_ts.get("cflow_v2", ""))
    cube_model_updated.setdefault("cflow_v2", treasury.fetch_model(f, "cflow_v2")["payload"]["model"].get("last_updated"))
    primary_raw = treasury.rows_to_values(cells, spec)
    fb_vals = treasury.rows_to_values(fb_cells, fb_spec)
    out = []
    keys = set(primary_raw) | set(fb_vals)
    for key in sorted(keys):
        p = primary_raw.get(key, {}).get("value")
        fb = fb_vals.get(key, {}).get("value")
        val, src = treasury.choose_capex(p, fb)
        if val is None:
            continue
        if src == "primary":
            out.append({"demarcation_code": key[0], "financial_year_end": key[1], "metric": spec.metric,
                        "value_rands": round(val, 2), "source_cube": spec.cube,
                        "item_codes": primary_raw[key]["item_codes"], "amount_type": "AUDA"})
        else:
            out.append({"demarcation_code": key[0], "financial_year_end": key[1], "metric": spec.metric,
                        "value_rands": round(val, 2), "source_cube": fb_spec.cube, "item_codes": "0310 (abs)",
                        "amount_type": "AUDA"})
    return out, []


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build the Phase 0 municipal data layer.")
    ap.add_argument("--refresh", action="store_true", help="ignore cached raw downloads and re-fetch everything")
    args = ap.parse_args()
    main(refresh=args.refresh)
