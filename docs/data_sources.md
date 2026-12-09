# Data sources — Phase 0 municipal benchmark

All figures are pulled programmatically by `python -m src.data.pipeline [--refresh]`; raw responses are cached in `data/raw/` (gitignored) and re-used unless `--refresh` is passed. Nothing is typed in by hand. Retrieval timestamps and the sources' own "last updated" stamps are in `data/provenance.json`. Reconciliation: `python -m src.data.reconcile` → `data/processed/reconciliation_report.md`.

Retrieval date of this build: 2026-12-09 (Treasury cube `last_updated` stamps 2026-12-08 / 2026-10-22 for the register).

## 1. National Treasury — Municipal Money API

| | |
|---|---|
| URL | `https://municipaldata.treasury.gov.za/api/cubes/<cube>/{model,facts,aggregate,members/<dim>}` |
| Publisher | National Treasury (Municipal Money, built with OpenUp). Underlying data: Section 71 / mSCOA returns signed off by MM/CFO, audited AFS, AGSA reports |
| Method | JSON API. `aggregate` with drilldowns on `demarcation.code`, `financial_year_end.year` and the item dimension pulls all municipalities in one request (paged, ≤ 5000 cells/page) |
| Politeness | one request at a time to Treasury, ≤ 4 threads elsewhere, 0.2 s minimum spacing, 5 retries with exponential back-off, 15 s connect / 180 s read timeout, generic User-Agent |
| Licence | National Treasury open data. Check municipaldata.treasury.gov.za for terms / attribution before redistributing |

Cubes used (all `amount_type.code = "AUDA"` audited actuals, `period_length.length = "year"`, FY = calendar year in which the financial year **ends**; FY2025 = year to 30 June 2025): `municipalities`, `incexp_v2`, `financial_position_v2`, `repmaint_v2`, `capital_v2`, `cflow_v2` (capex fallback only), `aged_debtor_v2`, `aged_creditor_v2`, `uifwexp`, `audit_opinions`. `grants_v2` and `officials` were inspected but not needed.

### Item codes per metric (`financials.csv`, `item_codes` column)

| metric | cube | codes | notes |
|---|---|---|---|
| total_operating_revenue | incexp_v2 | 2900 | "Total Revenue (excluding capital transfers and contributions)" |
| total_operating_expenditure | incexp_v2 | 4400 | "Total Expenditure". Checked: line items 3100–4300 sum to 4400 for every municipality-year (0 breaches > 2 %) |
| employee_related_costs | incexp_v2 | 3100 | |
| councillor_remuneration | incexp_v2 | 3200 | |
| service_charges_revenue | incexp_v2 | 0300+0400+0500+0600 | electricity + water + waste water + waste management |
| property_rates_revenue | incexp_v2 | 1800 | (0200 is a heading row with no data) |
| transfers_and_subsidies_revenue | incexp_v2 | 2200 | **operational** transfers and subsidies recognised |
| capital_transfers_revenue (extra) | incexp_v2 | 4600+4700 | capital grants (monetary + in-kind). Not in the contract; supplied so the modeller can build total-grant dependency |
| ppe_carrying_value | financial_position_v2 | 0230 | Property, plant and equipment |
| cash_and_equivalents | financial_position_v2 | 0120 | |
| repairs_and_maintenance | repmaint_v2 | 6001+6002+6003+6004 | no total row; the four cost types sum to the total (ties exactly to `capital_v2` REPAIR_MNT) |
| capital_expenditure | capital_v2 | capital_type NEW+RENEWAL+UPGRADING | DEPRECIATION and REPAIR_MNT are *not* capex. Fallback `cflow_v2` item 0310 (payments for capital assets, sign flipped) when the capital_v2 figure is < 1 % of it (28 municipality-years, e.g. Bergrivier FY2023/FY2024 where audited capital_v2 values are ≈ R0) |
| consumer_debtors_total | aged_debtor_v2 | 2000 (customer_group blank), measure `total_amount` | gross total by income source. The group-coded rows re-split the same total and must not be added |
| trade_creditors_total | aged_creditor_v2 | 1000, measure `total_amount` | **Total of all creditor categories** (bulk electricity/water, PAYE, VAT, pensions, loans, trade creditors 0700, AG, other), not only "Trade Creditors" (0700) |
| uifw_expenditure | uifwexp | unauthorised + irregular + fruitless | cube has no amount_type; null only if all three are null; a reported 0 is kept as 0 |

`audit_opinions.csv`: `audit_opinions` cube, FY2018–FY2025, `opinion.code` / `opinion.label`. `outstanding` means the report was not yet available.

### Caveats (Treasury)

- **The `municipalities` cube measure named `area` is POPULATION**, not km² (model: `column: population`; Bergrivier = 70,276 = Census 2022). It is read into `treasury_population` and used only to cross-check Census population. It is never used as an area.
- The register has 292 entities (8 A, 240 B, 44 C) and **no status field**; 35 B entities are disestablished (pre-2016/2021 mergers). `status` is derived (see §4).
- **Do not sum all items** in income/expenditure and financial-position cubes: sub-totals and totals sit in the same dimension (double counting). Only listed codes are used.
- `financial_position_v2` labels of the total rows (0190, 0310, 0320 …) are offset from their data (e.g. 0320 "Current liabilities" holds total assets). Only 0120 and 0230 are used.
- Plausibility rule: a reported **zero or negative** value for a must-be-positive metric (revenue, expenditure, employee costs, PPE, debtors, creditors, R&M) is a non-submission/corrupt return, so it is **set to null and logged** (`zero_reported` / `negative_reported`, 105 rows). Leaving it in would turn "no data" into a "perfect" ratio (e.g. creditor days = 0).
- `NW381` (Ratlou) FY2024 revenue = R0.8 m vs expenditure ≈ R19 m: kept but flagged `suspect_value` in the missing-data log.
- Repairs & maintenance is reported by cost type and most municipalities report only some (typically contracted services); R&M is therefore often understated against the Circular 71 8 % of PPE norm (median ≈ 2 %). `item_codes` shows which components were present.
- Cash-flow cube `0430` (closing cash) disagrees with financial-position cash for some municipalities (e.g. Bergrivier) — hence cash comes from `financial_position_v2` 0120.
- FY2025 audited data are still arriving for a handful of municipalities (see missing-data log); FY2026 is sparse and not pulled.
- District municipalities have no property-rates revenue and often no service-charge lines — shown as `missing` in the log, not as zero.
- Not publicly available (Phase 0 gap): staff headcount, organogram / vacancy rates, network length (km of pipes/roads), asset-register CRC. `employee_related_costs` is a **proxy** for staffing, not headcount.

## 2. Stats SA — Census 2022 Municipal Fact Sheet

| | |
|---|---|
| URL | `https://census.statssa.gov.za/assets/documents/2022/Census_2022_Municipal_factsheet-Web.pdf` (41 pp, Report No. 03-01-82) |
| Publisher | Statistics South Africa |
| Method | PDF text extraction with PyMuPDF (`src/data/statssa.py`); one value per text line, space thousands separators, comma decimals. Pages are classified by their heading text (demographics, households, services), not hard-coded page numbers (currently 0-indexed pp. 6–12, 20–27, 28–34) |
| Fields used | population 2011 & 2022; exponential growth % p.a. 2011–2022 (as published, not recomputed); average household size 2022; % piped water on site, % flush toilet connected to sewerage, % weekly refuse removal, % electricity for lighting (2022) |
| Licence | © Statistics South Africa; cite "Census 2022 Municipal Fact Sheet, Report 03-01-82". Confirm re-use terms on statssa.gov.za |

Caveats:
- Figures are on **2022 (MDB 2018/2021) boundaries**; the 2011 population is re-based to these boundaries, so it is comparable with 2022. Only the 205 locals + 8 metros + 44 districts (257) are in the fact sheet; disestablished municipalities have no census data (null).
- Locals are keyed by the printed code (`WC013  : Bergrivier`). Metros and districts appear **by name only** and are mapped to Treasury codes by normalised name (+ two spelling aliases: Bojanala → Bojanala Platinum, Thabo Mofutsanyane → Thabo Mofutsanyana); all 52 matched, none fuzzy (`data/processed/census_name_matches.csv`). Treasury's own names for a few locals are stale (e.g. EC135 "Vuyisile Mini" is Intsika Yethu in Census); codes, not names, are the join key.
- **Households are not published**; `households_2022 = population_2022 / avg_household_size_2022` (flag: derived). Average size is rounded to one decimal in the source, so households carry up to ~1.5 % rounding error.
- The parser hard-fails if Bergrivier ≠ 61,897 (2011) / 70,276 (2022) / 1.2 % growth. All 257 entities parse with every field present.

## 3. Land area (km²)

**Primary: Municipal Money profile pages** — `https://municipalmoney.gov.za/profiles/<geo_level>-<CODE>/` (e.g. `municipality-WC013`). The slug-less URL redirects to the canonical `…-WC013-bergrivier/`, so slugs are never derived. Published by National Treasury/OpenUp; boundaries from the Municipal Demarcation Board. The embedded `"geography"` JSON is decoded as an object and `square_kms` read from its top level (never from its nested `ancestors`). Only the small own-geography extract is cached (`data/raw/mm_geography/`). 213/213 A+B pages fetched, 0 failures. `area_source = mm_profile`.

**Districts: `derived_sum_of_locals`.** The profile pages' district `square_kms` is **wrong** (West Coast DC1 shows 3,130 km² vs ≈ 31,000 true), so a district's area = Σ area of its active member locals (`parent_code`). If any member has no area the district is left null (never a partial sum). Result for DC1: 31,140 km² (Wikipedia 31,119).

**Cross-check / fallback: Wikipedia** "List of municipalities in South Africa" (`en.wikipedia.org/w/api.php?action=parse…`, CC BY-SA 4.0) — km² and Census 2022 population per municipality. Used (1) to define the 257 current municipalities, (2) to flag any area or population difference > 2 % (`area_mismatch_wiki`, `pop_mismatch_wiki` in `data_flags` and in the missing-data log), (3) as `wikipedia_fallback` area only if the Municipal Money page fails (not triggered in this build). Wikipedia is a secondary source and its figures are never preferred over the primary sources.

## 4. How `status` (active / disestablished) is derived

`active` = listed in the current-municipality tables of the Wikipedia article (257 = 8 A + 205 B + 44 C). Independent evidence is compared in the reconciliation report: presence in the Census 2022 fact sheet and presence of audited FY2024/25 financial data. All three signals agree for all 292 entities (257 yes / 35 no). The Treasury cube `demarcation_changes` stops at 2016 and was not used.

## 5. Derived fields

| field | formula |
|---|---|
| households_2022 | population_2022 / avg_household_size_2022 |
| density_per_km2 | population_2022 / area_km2 |
| district area_km2 | sum of active member locals' area_km2 |
| status | see §4 |

## 6. Supporting files written by the pipeline (beyond contracts §2)

- `data/processed/source_crosscheck.csv` — per entity: Census / Wikipedia / Treasury population, MM / Wikipedia area, % differences, and evidence for `status`.
- `data/processed/financial_sanity_checks.csv` — Bergrivier/Cape Town opex magnitude checks, opex-vs-sum-of-lines check, opex/revenue extremes.
- `data/processed/census_name_matches.csv` — metro/district name → code mapping and method.
- `data/processed/reconciliation_report.md` — from `python -m src.data.reconcile`.
