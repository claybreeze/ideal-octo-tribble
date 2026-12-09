"""National Treasury "Municipal Money" API (municipaldata.treasury.gov.za).

Pure functions (``build_cut``, ``rows_to_values``, ``apply_plausibility`` ...) are
separated from the network functions (``fetch_*``) so they can be unit-tested.

Item codes were chosen after inspecting ``members/item`` of every cube (probed
2026-12-08/09).  Key facts:

* incexp_v2 (Statement of Financial Performance): 2900 = Total Revenue (excluding
  capital transfers), 4400 = Total Expenditure.  Revenue lines 0300-0600 are the
  four service-charge lines, 1800 = property rates, 2200 = operational transfers.
  Summing *all* items double counts (subtotals 2900/4400/4500... sit in the same
  dimension) so only specific codes are selected.
* financial_position_v2: 0120 = cash and cash equivalents, 0230 = property, plant
  and equipment.  NB the labels of the total/sub-total rows (0190, 0310, 0320 ...)
  are offset from the data (e.g. 0320 labelled "Current liabilities" holds TOTAL
  ASSETS) - we never use those rows.
* repmaint_v2: no total row; 6001-6004 are the four cost types (employee, inventory,
  contracted, operational) and sum to the total R&M (ties to capital_v2 REPAIR_MNT).
* capital_v2: no item total; capital expenditure = NEW + RENEWAL + UPGRADING
  capital types (DEPRECIATION and REPAIR_MNT are NOT capex).
* aged_debtor_v2: item 2000 "Total By Income Source" with customer_group '' is the
  gross total.  (Rows with customer_group 22xx/23xx/24xx re-split the same total, so
  they must not be added; the empty-string group cannot be used in a cut - the API
  returns HTTP 500 - so customer_group is drilled and filtered client-side.)
* aged_creditor_v2: item 1000 "Total" (sum of 0100-0900).
* uifwexp: items unauthorised + irregular + fruitless (no totals in the cube).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

import pandas as pd

from . import config
from .http import Fetcher

# --------------------------------------------------------------------------
# Metric specification
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MetricSpec:
    metric: str
    cube: str
    codes: tuple[str, ...]
    dim: str = "item.code"          # dimension the codes belong to
    measure: str = "amount.sum"      # aggregate key in the response
    extra_cut: tuple[tuple[str, tuple], ...] = ()  # additional (ref, values) cut
    # extra drilldowns (needed when a dimension must be filtered client-side) and the row filter
    drill_extra: tuple[str, ...] = ()
    row_filter: tuple[tuple[str, Any], ...] = ()
    # True: a reported value <= 0 is implausible for this metric (treated as missing)
    must_be_positive: bool = False
    label: str = ""

    @property
    def item_codes(self) -> str:
        return "+".join(self.codes)


_AUD = (("amount_type.code", ("AUDA",)), ("period_length.length", ("year",)))

METRIC_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("total_operating_revenue", "incexp_v2", ("2900",), extra_cut=_AUD, must_be_positive=True,
               label="Total Revenue (excluding capital transfers and contributions)"),
    MetricSpec("total_operating_expenditure", "incexp_v2", ("4400",), extra_cut=_AUD, must_be_positive=True,
               label="Total Expenditure"),
    MetricSpec("employee_related_costs", "incexp_v2", ("3100",), extra_cut=_AUD, must_be_positive=True,
               label="Employee related costs"),
    MetricSpec("councillor_remuneration", "incexp_v2", ("3200",), extra_cut=_AUD, label="Remuneration of councillors"),
    MetricSpec("service_charges_revenue", "incexp_v2", ("0300", "0400", "0500", "0600"), extra_cut=_AUD,
               label="Service charges: electricity + water + waste water + waste management"),
    MetricSpec("property_rates_revenue", "incexp_v2", ("1800",), extra_cut=_AUD, label="Property rates"),
    MetricSpec("transfers_and_subsidies_revenue", "incexp_v2", ("2200",), extra_cut=_AUD,
               label="Transfers and subsidies - operational (grants recognised as operating revenue)"),
    MetricSpec("capital_transfers_revenue", "incexp_v2", ("4600", "4700"), extra_cut=_AUD,
               label="Transfers and subsidies - capital (monetary + in-kind); EXTRA metric, not in contract"),
    MetricSpec("ppe_carrying_value", "financial_position_v2", ("0230",), extra_cut=_AUD, must_be_positive=True,
               label="Property, plant and equipment (carrying value)"),
    MetricSpec("cash_and_equivalents", "financial_position_v2", ("0120",), extra_cut=_AUD,
               label="Cash and cash equivalents"),
    MetricSpec("repairs_and_maintenance", "repmaint_v2", ("6001", "6002", "6003", "6004"), extra_cut=_AUD,
               must_be_positive=True, label="Repairs and maintenance (employee + inventory + contracted + operational)"),
    MetricSpec("capital_expenditure", "capital_v2", ("NEW", "RENEWAL", "UPGRADING"), dim="capital_type.code",
               extra_cut=_AUD, label="Capital expenditure (new + renewal + upgrading)"),
    MetricSpec("consumer_debtors_total", "aged_debtor_v2", ("2000",), measure="total_amount.sum",
               extra_cut=_AUD, drill_extra=("customer_group.code",), row_filter=(("customer_group.code", ""),),
               must_be_positive=True,
               label="Consumer debtors, gross total by income source"),
    MetricSpec("trade_creditors_total", "aged_creditor_v2", ("1000",), measure="total_amount.sum", extra_cut=_AUD,
               must_be_positive=True, label="Creditors age analysis - Total"),
    MetricSpec("uifw_expenditure", "uifwexp", ("unauthorised", "irregular", "fruitless"), label="UIFW expenditure"),
)

SPEC_BY_METRIC = {s.metric: s for s in METRIC_SPECS}

# Cash-flow statement "Capital assets" payments - fallback for capital_expenditure when the
# capital_v2 audited figures are corrupt (e.g. Bergrivier FY2023/24 sum to ~R0).
CAPEX_FALLBACK = MetricSpec("capital_expenditure", "cflow_v2", ("0310",), extra_cut=_AUD,
                            label="Cash flow: payments for capital assets (fallback)")
CAPEX_FALLBACK_RATIO = 0.01  # primary < 1 % of fallback => treat primary as corrupt

# Extra items fetched only for the sanity check (sum of expenditure lines vs total)
INCEXP_EXPENDITURE_LINES = ("3100", "3200", "3300", "3400", "3500", "3600", "3700", "3800", "3900",
                            "4000", "4100", "4200", "4300")


# --------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------


def _fmt_cut_value(v: Any) -> str:
    return str(v) if isinstance(v, int) and not isinstance(v, bool) else '"' + str(v) + '"'


def build_cut(parts: Iterable[tuple[str, Iterable]]) -> str:
    """Build a Babbage ``cut`` string: ``ref:v1;v2|ref2:"x"`` (strings quoted, ints bare)."""
    out = []
    for ref, values in parts:
        out.append(ref + ":" + ";".join(_fmt_cut_value(v) for v in values))
    return "|".join(out)


def rows_to_values(rows: list[dict], spec: MetricSpec, code_key: str = "demarcation.code",
                   year_key: str = "financial_year_end.year") -> dict[tuple[str, int], dict]:
    """Collapse aggregate rows to ``{(demarcation_code, year): {"value", "item_codes"}}``.

    Rows for the spec's codes are summed.  If every contributing row is null the value is
    ``None`` (missing), not zero.  Duplicate (code, year, item) rows are an error because
    that would silently double count.
    """
    acc: dict[tuple[str, int], dict] = {}
    seen: set[tuple[str, int, str]] = set()
    for r in rows:
        item = r.get(spec.dim)
        if item not in spec.codes:
            continue
        if any(r.get(k) != want for k, want in spec.row_filter):
            continue
        key = (r[code_key], int(r[year_key]))
        dup = (key[0], key[1], item)
        if dup in seen:
            raise ValueError(f"duplicate aggregate row {dup} for metric {spec.metric}")
        seen.add(dup)
        v = r.get(spec.measure)
        slot = acc.setdefault(key, {"value": None, "items": []})
        if v is not None:
            slot["value"] = (slot["value"] or 0.0) + float(v)
            slot["items"].append(item)
    return {
        k: {"value": s["value"], "item_codes": "+".join(sorted(s["items"], key=spec.codes.index))}
        for k, s in acc.items()
    }


def apply_plausibility(spec: MetricSpec, value: float | None) -> tuple[float | None, str | None]:
    """Return ``(value, issue)``.  Values that cannot be right are nulled and reported.

    A reported 0 (or negative) for a quantity that must be positive (total revenue, PPE,
    creditors ...) is a non-submission / corrupt return, not a real zero.  Scoring it
    would turn "no data" into "perfect" (e.g. creditor days = 0), so it is set to null.
    """
    if value is None:
        return None, None
    if spec.must_be_positive and value <= 0:
        kind = "zero_reported" if value == 0 else "negative_reported"
        return None, kind
    return value, None


def choose_capex(primary: float | None, fallback: float | None) -> tuple[float | None, str]:
    """Pick capital expenditure: capital_v2 unless it is ~0 while cash-flow capex is material.

    Returns ``(value, source)`` with source in ``primary|fallback_cflow|none``.
    The cash-flow figure is a cash payment (may include VAT/timing) so it is only a fallback.
    """
    fb = abs(fallback) if fallback is not None else None
    if primary is not None and primary > 0 and not (fb and primary < CAPEX_FALLBACK_RATIO * fb):
        return primary, "primary"
    if fb is not None and fb > 0:
        return fb, "fallback_cflow"
    if primary is not None and primary > 0:
        return primary, "primary"
    return None, "none"


# --------------------------------------------------------------------------
# Network functions
# --------------------------------------------------------------------------


def cube_url(cube: str, endpoint: str) -> str:
    return f"{config.TREASURY_BASE}/{cube}/{endpoint}"


def fetch_model(f: Fetcher, cube: str) -> dict:
    return f.get_json(cube_url(cube, "model"), namespace="treasury_model")


def fetch_members(f: Fetcher, cube: str, dimension: str) -> dict:
    return f.get_json(cube_url(cube, f"members/{dimension}"), {"pagesize": 5000}, namespace="treasury_members")


def fetch_aggregate(f: Fetcher, cube: str, cut: str, drilldown: str, aggregates: str | None = None,
                    pagesize: int = 5000) -> tuple[list[dict], str]:
    """Fetch every page of an aggregate query. Returns ``(cells, fetched_at)``."""
    cells: list[dict] = []
    fetched_at = ""
    page = 1
    while True:
        params = {"cut": cut, "drilldown": drilldown, "pagesize": pagesize, "page": page}
        if aggregates:
            params["aggregates"] = aggregates
        w = f.get_json(cube_url(cube, "aggregate"), params, namespace="treasury_agg")
        payload = w["payload"]
        fetched_at = w["fetched_at"]
        cells.extend(payload["cells"])
        total = payload.get("total_cell_count", len(cells))
        if len(cells) >= total or not payload["cells"]:
            break
        page += 1
    return cells, fetched_at


def fetch_register(f: Fetcher) -> tuple[pd.DataFrame, str]:
    """Municipalities cube -> tidy register (area measure is POPULATION; renamed)."""
    w = f.get_json(cube_url("municipalities", "facts"), {"pagesize": 1000}, namespace="treasury_facts")
    return parse_register(w["payload"]["data"]), w["fetched_at"]


def parse_register(records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    df = df.rename(columns={
        "municipality.demarcation_code": "demarcation_code",
        "municipality.name": "name",
        "municipality.province_code": "province_code",
        "municipality.category": "category",
        "municipality.miif_category": "miif_category",
        "municipality.parent_code": "parent_code",
        "area": "treasury_population",  # NB: the cube calls this "area" but it is POPULATION
    })
    keep = ["demarcation_code", "name", "province_code", "category", "miif_category", "parent_code",
            "treasury_population"]
    df = df[keep].copy()
    for c in ("miif_category", "parent_code"):
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["name"] = df["name"].astype(str).str.strip()
    return df.sort_values("demarcation_code").reset_index(drop=True)


def _years_cut() -> tuple[str, tuple]:
    return ("financial_year_end.year", tuple(config.FINANCIAL_YEARS))


def fetch_metric(f: Fetcher, spec: MetricSpec, years: Iterable[int] | None = None,
                 codes_override: Iterable[str] | None = None) -> tuple[list[dict], str]:
    parts = [("financial_year_end.year", tuple(years or config.FINANCIAL_YEARS))]
    parts += [(ref, vals) for ref, vals in spec.extra_cut]
    parts.append((spec.dim, tuple(codes_override or spec.codes)))
    cut = build_cut(parts)
    drill = "|".join(["demarcation.code", "financial_year_end.year", spec.dim, *spec.drill_extra])
    return fetch_aggregate(f, spec.cube, cut, drill, spec.measure)


def fetch_audit_opinions(f: Fetcher) -> tuple[list[dict], str]:
    cut = build_cut([("financial_year_end.year", tuple(config.AUDIT_YEARS))])
    drill = "demarcation.code|financial_year_end.year|opinion.code|opinion.label"
    cells, fetched_at = fetch_aggregate(f, "audit_opinions", cut, drill, "_count")
    return cells, fetched_at


def parse_audit_opinions(cells: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(cells)
    if df.empty:
        return pd.DataFrame(columns=["demarcation_code", "financial_year_end", "opinion_code", "opinion_label"])
    df = df.rename(columns={
        "demarcation.code": "demarcation_code",
        "financial_year_end.year": "financial_year_end",
        "opinion.code": "opinion_code",
        "opinion.label": "opinion_label",
    })
    df = df[["demarcation_code", "financial_year_end", "opinion_code", "opinion_label"]]
    return df.sort_values(["demarcation_code", "financial_year_end"]).reset_index(drop=True)
