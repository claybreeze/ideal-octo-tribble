"""Ratio catalogue: every ratio, its formula, direction, Treasury norm and provenance.

All Treasury norms are taken from MFMA Circular 71 (Uniform Financial Ratios and
Norms, 2014). A norm is only ever a *lower* or *upper* bound where the circular
gives one; we never tighten it. Where our public-data version of a ratio is not
identical to the circular's formula, the ratio is marked provisional.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

C71 = "MFMA Circular 71 (Uniform Financial Ratios and Norms, 17 January 2014), Annexure 1"


@dataclass(frozen=True)
class RatioSpec:
    ratio_id: str
    label: str
    unit: str
    formula: str
    direction: str            # higher_better / lower_better / context / norm_band
    family: str               # demand / spend / staffing_proxy / infrastructure / financial_health / service_access
    num: Optional[str]        # column in the wide input frame (None = not a quotient)
    den: Optional[str] = None
    mult: float = 1.0
    fmt: str = "decimal"      # rand / pct / days / months / count / decimal / km2
    short: str = ""           # sentence subject used in messages
    norm_low: Optional[float] = None
    norm_high: Optional[float] = None
    norm_source: Optional[str] = None
    provisional: bool = False  # provisional status of the NORM (None norm -> False)
    flaggable: bool = True     # eligible for peer-outlier flags
    # which input columns must be present
    needs: tuple = ()


def _pc(rid, label, num, formula, short, den="population_2022", unit="R per resident", fam="spend",
        direction="context", **kw):
    return RatioSpec(rid, label, unit, formula, direction, fam, num, den, 1.0, "rand", short, **kw)


SPECS = [
    # ---- demand (drivers of peer grouping; Nico's thesis) ----
    RatioSpec("population", "Population (Census 2022)", "residents", "Stats SA Census 2022 population",
              "context", "demand", "population_2022", None, 1, "count", "Population", flaggable=False),
    RatioSpec("households", "Households (derived)", "households",
              "population_2022 / average household size 2022", "context", "demand",
              "households_2022", None, 1, "count", "Households", flaggable=False),
    RatioSpec("area_km2", "Land area", "km²", "Municipal Money / MDB boundary area", "context", "demand",
              "area_km2", None, 1, "km2", "Land area", flaggable=False),
    RatioSpec("density", "Population density", "residents per km²", "population_2022 / area_km2",
              "context", "demand", "density_per_km2", None, 1, "decimal", "Population density", flaggable=False),
    RatioSpec("growth", "Population growth 2011-2022", "% p.a.", "Stats SA exponential growth rate, 2011-2022",
              "context", "demand", "growth_rate_2011_2022", None, 1, "pct", "Population growth", flaggable=False),

    # ---- spend ----
    _pc("opex_per_capita", "Operating expenditure per resident", "total_operating_expenditure",
        "total_operating_expenditure / population_2022", "Operating expenditure per resident"),
    _pc("opex_per_household", "Operating expenditure per household", "total_operating_expenditure",
        "total_operating_expenditure / households_2022", "Operating expenditure per household",
        den="households_2022", unit="R per household"),
    _pc("opex_per_km2", "Operating expenditure per km²", "total_operating_expenditure",
        "total_operating_expenditure / area_km2", "Operating expenditure per km²",
        den="area_km2", unit="R per km²"),
    _pc("revenue_per_capita", "Operating revenue per resident", "total_operating_revenue",
        "total_operating_revenue / population_2022", "Operating revenue per resident"),
    _pc("councillor_cost_per_capita", "Councillor remuneration per resident", "councillor_remuneration",
        "councillor_remuneration / population_2022", "Councillor remuneration per resident"),

    # ---- staffing proxy (no public headcount exists) ----
    _pc("employee_cost_per_capita", "Employee-related cost per resident (staffing proxy)",
        "employee_related_costs", "employee_related_costs / population_2022",
        "Employee costs per resident", fam="staffing_proxy"),
    _pc("employee_cost_per_household", "Employee-related cost per household (staffing proxy)",
        "employee_related_costs", "employee_related_costs / households_2022",
        "Employee costs per household", den="households_2022", unit="R per household", fam="staffing_proxy"),
    RatioSpec("employee_cost_pct_opex", "Remuneration (employees + councillors) as % of operating expenditure",
              "% of opex", "(employee_related_costs + councillor_remuneration) / total_operating_expenditure x 100",
              "norm_band", "staffing_proxy", "remuneration", "total_operating_expenditure", 100, "pct",
              "Remuneration as a share of operating expenditure", norm_low=25.0, norm_high=40.0,
              norm_source=C71 + " s2D.3, 'Remuneration (Employee Related Costs and Councillors' Remuneration) "
                                "/ Total Operating Expenditure': 'The norm range between 25% and 40%'",
              needs=("employee_related_costs", "councillor_remuneration")),

    # ---- infrastructure ----
    RatioSpec("rm_pct_ppe", "Repairs & maintenance as % of PPE carrying value", "% of PPE",
              "repairs_and_maintenance / ppe_carrying_value x 100", "higher_better", "infrastructure",
              "repairs_and_maintenance", "ppe_carrying_value", 100, "pct",
              "Repairs and maintenance as a share of PPE carrying value", norm_low=8.0, norm_high=None,
              norm_source=C71 + " s1A.3, 'Repairs and Maintenance as a % of Property, Plant and Equipment, "
                                "Investment Property (Carrying Value)': 'The norm is 8%'. The circular only "
                                "treats 'a ratio below the norm' as a weakness, so only a shortfall counts. "
                                "Provisional: public R&M is under-reported and the base excludes investment property",
              provisional=True),
    _pc("rm_per_km2", "Repairs & maintenance per km²", "repairs_and_maintenance",
        "repairs_and_maintenance / area_km2", "Repairs and maintenance per km²", den="area_km2",
        unit="R per km²", fam="infrastructure"),
    _pc("capex_per_capita", "Capital expenditure per resident", "capital_expenditure",
        "capital_expenditure / population_2022", "Capital expenditure per resident", fam="infrastructure"),
    _pc("capex_per_km2", "Capital expenditure per km²", "capital_expenditure",
        "capital_expenditure / area_km2", "Capital expenditure per km²", den="area_km2",
        unit="R per km²", fam="infrastructure"),
    _pc("ppe_per_capita", "PPE carrying value per resident", "ppe_carrying_value",
        "ppe_carrying_value / population_2022", "PPE carrying value per resident", fam="infrastructure"),

    # ---- financial health ----
    RatioSpec("own_revenue_share", "Own-revenue share (rates + service charges)", "% of revenue",
              "(property_rates_revenue + service_charges_revenue) / total_operating_revenue x 100",
              "higher_better", "financial_health", "own_revenue", "total_operating_revenue", 100, "pct",
              "Own revenue (rates and service charges) as a share of operating revenue",
              needs=("property_rates_revenue", "service_charges_revenue")),
    RatioSpec("grant_dependency", "Grant dependency", "% of revenue",
              "transfers_and_subsidies_revenue / total_operating_revenue x 100", "context",
              "financial_health", "transfers_and_subsidies_revenue", "total_operating_revenue", 100, "pct",
              "Grant dependence (transfers and subsidies as a share of operating revenue)"),
    RatioSpec("debtor_days", "Consumer debtor days", "days",
              "consumer_debtors_total / (property_rates + service_charges revenue) x 365", "norm_band",
              "financial_health", "consumer_debtors_total", "own_revenue", 365, "days",
              "Consumer debtor days", norm_low=None, norm_high=30.0,
              norm_source=C71 + " s1B.3, 'Net Debtors Days' = ((Gross Debtors - Bad Debt Provision) / Billed "
                                "Revenue) x 365: 'The norm is 30 Days'. Provisional: public data gives gross "
                                "debtors (no provision deducted), which overstates days",
              provisional=True, needs=("property_rates_revenue", "service_charges_revenue")),
    RatioSpec("creditor_days", "Creditor payment days", "days",
              "trade_creditors_total / (opex - employee costs - councillor remuneration) x 365", "norm_band",
              "financial_health", "trade_creditors_total", "creditor_base", 365, "days",
              "Creditor payment days", norm_low=None, norm_high=30.0,
              norm_source=C71 + " s2D.1, 'Creditors Payment Period (Trade Creditors)' = Trade Creditors "
                                "Outstanding / Credit Purchases (Operating and Capital) x 365: 'The norm is 30 "
                                "days'. Provisional: credit purchases are approximated by opex less employee and "
                                "councillor costs (capital purchases not included)",
              provisional=True, needs=("employee_related_costs", "councillor_remuneration")),
    RatioSpec("cash_coverage_months", "Cash coverage", "months",
              "cash_and_equivalents / (total_operating_expenditure / 12)", "norm_band", "financial_health",
              "cash_and_equivalents", "total_operating_expenditure", 12, "months",
              "Cash coverage of operating costs", norm_low=1.0, norm_high=None,
              norm_source=C71 + " s1C.1, 'Cash/Cost Coverage Ratio (Excluding Unspent Conditional Grants)': "
                                "'The norm range between 1 month to 3 months'. Applied as a minimum of 1 month: "
                                "the circular names only 'a ratio below the norm' as a risk and says more cash "
                                "means lower risk. Provisional: public data cannot exclude unspent grants, "
                                "overdraft or non-cash expenses",
              provisional=True),
    RatioSpec("uifw_pct_opex", "UIFW expenditure as % of operating expenditure", "% of opex",
              "uifw_expenditure / total_operating_expenditure x 100", "lower_better", "financial_health",
              "uifw_expenditure", "total_operating_expenditure", 100, "pct",
              "Unauthorised, irregular, fruitless and wasteful expenditure as a share of operating expenditure"),

    # ---- service access (context) ----
    RatioSpec("pct_piped_water", "Households with piped water", "%", "Stats SA Census 2022", "context",
              "service_access", "pct_piped_water_2022", None, 1, "pct", "Piped water access", flaggable=False),
    RatioSpec("pct_flush_toilet", "Households with flush toilet", "%", "Stats SA Census 2022", "context",
              "service_access", "pct_flush_toilet_2022", None, 1, "pct", "Flush toilet access", flaggable=False),
    RatioSpec("pct_refuse_weekly", "Households with weekly refuse removal", "%", "Stats SA Census 2022",
              "context", "service_access", "pct_refuse_weekly_2022", None, 1, "pct", "Weekly refuse removal",
              flaggable=False),
    RatioSpec("pct_electricity", "Households with electricity for lighting", "%", "Stats SA Census 2022",
              "context", "service_access", "pct_electricity_2022", None, 1, "pct", "Electricity access",
              flaggable=False),
]

SPEC_BY_ID = {s.ratio_id: s for s in SPECS}

# Provisional (non-statutory) thresholds -- every one is surfaced as provisional=True on its flag.
OUTLIER_Z = 2.0               # |robust z| >= 2 -> peer outlier (conventional, not statutory)
UIFW_PCT_OPEX_THRESHOLD = 1.0  # UIFW >= 1% of opex -> red flag (provisional; no statutory materiality)
MIN_PEER_N = 5                 # minimum valid values in a peer group before scoring
RED_FLAG_OPINIONS = ("adverse", "disclaimer")

# Financial input metrics the model reads (contracts section 2).
FIN_METRICS = [
    "total_operating_revenue", "total_operating_expenditure", "employee_related_costs",
    "councillor_remuneration", "repairs_and_maintenance", "capital_expenditure", "ppe_carrying_value",
    "cash_and_equivalents", "consumer_debtors_total", "trade_creditors_total", "service_charges_revenue",
    "property_rates_revenue", "transfers_and_subsidies_revenue", "uifw_expenditure",
]
