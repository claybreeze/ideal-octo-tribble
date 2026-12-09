# Build Contracts — Phase 0 Municipal Benchmark Model

This is the shared specification every teammate builds against. If you need to change a contract, say so in your final report rather than silently diverging. Read `context.md` (repo root) first.

## 0. Stack and layout

- Python 3.14 (installed), FastAPI, uvicorn, pandas, pytest, SQLite (stdlib `sqlite3`). React 18 + Vite for the UI.
- One-command run: `python run.py` builds the SQLite DB if missing, builds the frontend if `dist/` is missing, and serves **everything on http://localhost:3000** (FastAPI serves `/api/*` and the built React app as static files). Dev mode: `npm run dev` (Vite on 3000, proxying `/api` to uvicorn on 8000).

```
src/data/        ingestion + reconciliation (Data Engineer)
src/model/       peer groups, ratios, flags (Data Modeler) — pure Python, no FastAPI imports
src/api/         FastAPI app + SQLite loader (Backend)
src/web/         Vite entry: index.html, main.jsx, api.js (Frontend)
src/components/  React components (Frontend)
data/raw/        cached raw downloads (gitignored; re-creatable)
data/processed/  committed, reproducible CSV/JSON outputs
data/provenance.json
tests/           pytest (QA); tests/report.md
docs/            contracts.md, data_sources.md, model_method.md, build_summary.md
```

Teammates must NOT run `git commit` — the lead commits as each piece lands.

## 1. Confirmed facts about the sources (probed 2026-12-08)

**Municipal Money / National Treasury API** — `https://municipaldata.treasury.gov.za/api/cubes/<cube>/{model,facts,aggregate,members/<dim>}`
- Cube list: municipalities, incexp_v2, financial_position_v2, cflow_v2, capital_v2, repmaint_v2, aged_debtor_v2, aged_creditor_v2, grants_v2, uifwexp, audit_opinions, demarcation_changes, officials (+ legacy v1 cubes for pre-2019/20).
- `municipalities` cube: `municipality.demarcation_code`, name, long_name, parent_code, province_code, category (A/B/C), miif_category (A, B1–B4, C1, C2). **Its measure named `area` is actually POPULATION** (model says `column: population`; Bergrivier WC013 = 70,276 = Census 2022). Never treat it as km².
- v2 cubes use dimension `demarcation.code` (NOT `municipality.demarcation_code`), plus `item`, `function`, `financial_year_end.year`, `period_length.length` (year/month), `amount_type.code` (AUDA = audited actual; ORGB/ADJB budgets).
- Audited annual (`AUDA`, `period_length.length:year`) data exists FY ending 2018–2025; 2026 is sparse. **Item structure changed around 2023 — summing all items double-counts (sub-totals + totals, revenue + expenditure).** Always select specific item codes; inspect `members/item` first.
- Every cube model has `last_updated` → record it in provenance.

**Stats SA — Census 2022 Municipal Fact Sheet (Report 03-01-82, revised edition)**
- `https://census.statssa.gov.za/assets/documents/2022/Census_2022_Municipal_factsheet-Web.pdf` (41 pp, PyMuPDF installed).
- Per province/district/local municipality on 2022 (MDB 2018/2021) boundaries: population 2011 & 2022, exponential growth % p.a. 2001–11 and 2011–22 (pp. 7–13), average household size 2011 & 2022 (pp. 21–28), % piped water / flush toilet / weekly refuse / electricity for lighting (pp. 29–35). Rows look like `WC013  : Bergrivier` for locals; districts and metros appear by name only (match on name → code).
- Numbers use space thousands separators and comma decimals (`61 897`, `2,9`).
- Households are NOT published directly here → `households_2022 = population_2022 / avg_household_size_2022`, marked `derived`.

**Land area (km²)** — Municipal Money profile pages `https://municipalmoney.gov.za/profiles/<geo_level>-<CODE>-<slug>/` embed JSON with `"geography": {..., "square_kms": ...}` (MDB boundaries). Bergrivier = 4,409.46 km². **District `square_kms` values are wrong** (West Coast DC1 shows 3,130 km², true ≈ 31,000) → district area = sum of member locals (flag `derived_sum_of_locals`). Cross-check every area and population against Wikipedia "List of municipalities in South Africa" (km² + Census 2022 pop, secondary source) and log discrepancies > 2%.

**Not available in public data (Phase 0 gap, document it):** staff headcount, organogram/vacancy rates, network length (km pipes/roads), asset register CRC. Use employee-related cost as the staffing proxy and flag it as a proxy.

## 2. Data layer output (Data Engineer → everyone)

`data/processed/municipalities.csv` — one row per entity in the Treasury municipalities cube (include disestablished ones, with `status`):

| column | type | notes |
|---|---|---|
| demarcation_code | str PK | e.g. WC013, CPT, DC1 |
| name | str | short name, e.g. Bergrivier |
| province_code | str | |
| category | str | A / B / C |
| miif_category | str | A, B1–B4, C1, C2 (blank if unknown) |
| parent_code | str | district code for locals |
| status | str | `active` (one of the 257 current) or `disestablished` |
| population_2011 | int | Stats SA (2022 boundaries) |
| population_2022 | int | Stats SA |
| growth_rate_2011_2022 | float | % p.a., as published by Stats SA |
| avg_household_size_2022 | float | |
| households_2022 | float | derived |
| area_km2 | float | |
| area_source | str | `mm_profile` / `derived_sum_of_locals` / `wikipedia_fallback` |
| density_per_km2 | float | population_2022 / area_km2 |
| pct_piped_water_2022, pct_flush_toilet_2022, pct_refuse_weekly_2022, pct_electricity_2022 | float | Stats SA |
| data_flags | str | `;`-separated codes, e.g. `missing_census;area_mismatch_wiki` |

`data/processed/financials.csv` — long format, one row per (code, financial_year_end, metric):
`demarcation_code, financial_year_end, metric, value_rands, source_cube, item_codes, amount_type`

Required `metric` values (audited actuals, annual): `total_operating_revenue`, `total_operating_expenditure`, `employee_related_costs`, `councillor_remuneration`, `repairs_and_maintenance`, `capital_expenditure`, `ppe_carrying_value`, `cash_and_equivalents`, `consumer_debtors_total` (aged debtors, gross), `trade_creditors_total`, `service_charges_revenue`, `property_rates_revenue`, `transfers_and_subsidies_revenue` (grants recognised), `uifw_expenditure` (sum of unauthorised + irregular + fruitless & wasteful), and `audit_opinion` in a separate file `audit_opinions.csv` (`demarcation_code, financial_year_end, opinion_code, opinion_label`). Pull at least the latest 3 complete years (FY ending 2023, 2024, 2025).

`data/processed/missing_data_log.csv` — `demarcation_code, name, dataset, field, issue, detail`. **Every active municipality missing any field gets a row. Nothing is silently dropped.**

`data/provenance.json` — list of `{dataset, source_name, url, publisher, retrieved_at (ISO), source_last_updated, method (api|pdf_parse|html_scrape|derived), licence_note, caveats}`.

Entry point: `python -m src.data.pipeline [--refresh]` (uses `data/raw/` cache unless `--refresh`). Reconciliation: `python -m src.data.reconcile` writes `data/processed/reconciliation_report.md` (counts, joins, mismatches, which of 257 are fully/partially covered).

## 3. Model layer (Data Modeler → Backend)

Pure functions over pandas DataFrames, in `src/model/`. Public interface (`src/model/__init__.py`):

```python
build_benchmark(municipalities: pd.DataFrame, financials: pd.DataFrame,
                audit: pd.DataFrame, year: int | None = None) -> BenchmarkResult
```
`BenchmarkResult` (dataclass) with DataFrames:
- `entities` — municipalities + `peer_group_id`, `peer_group_label`, `peer_basis` (plain-English reason)
- `peer_groups` — `peer_group_id, label, description, category_scope, member_count, rule`
- `ratios` — long: `demarcation_code, ratio_id, value, year, numerator, denominator, status` (`ok` / `missing_input` / `zero_denominator`)
- `ratio_defs` — `ratio_id, label, unit, formula, direction` (`higher_better` / `lower_better` / `context` / `norm_band`), `norm_low, norm_high, norm_source, provisional (bool), family` (demand / spend / staffing_proxy / infrastructure / financial_health / service_access)
- `peer_stats` — `peer_group_id, ratio_id, n, p25, median, p75, min, max`
- `scores` — `demarcation_code, ratio_id, peer_position` (percentile within group, 0–100, interpolated), `robust_z` ((value − median)/(IQR/1.349), continuous), `norm_gap` (continuous distance outside Treasury norm band, 0 if inside, null if no norm)
- `flags` — `demarcation_code, ratio_id, flag_type` (`peer_outlier_high`/`peer_outlier_low`/`outside_treasury_norm`/`red_flag`), `severity` (continuous, = |robust_z| or norm_gap), `message`, `provisional`

Rules (non-negotiable, from context.md §2.8):
- No banded/cliff scoring — percentiles and z-scores are continuous/interpolated.
- Missing input → `status=missing_input`, excluded from peer stats, shown as "no data"; never scored as a pass or as 100%.
- Treasury norms must be quoted exactly from MFMA Circular 71 (cite circular + ratio name); nothing stricter. Any threshold not from a statute/circular is `provisional=True`.
- Peer groups: start from MIIF category, refine by population, area/density and growth (Scotland LGBF family-group idea). Deterministic, documented, minimum 8 members per group (merge if smaller), every group gets a plain-English label (e.g. "B3 small-town · low density · growing"). Metros (8) form one group; districts grouped as C1 vs C2. Document in `docs/model_method.md`.
- Outlier flag threshold (|robust_z| ≥ 2.0 by default) is provisional — label it as such.

Minimum ratio set: population, households, area_km2, density, growth (demand family); opex per capita / per household / per km²; employee costs per capita and as % of opex (norm 25–40%, Circular 71); councillor remuneration per capita; R&M as % of PPE carrying value (norm 8%, Circular 71) and per km²; capex per capita and per km²; own-revenue share; grant dependency; consumer debtor days (norm ≤30, Circular 71 — verify exact wording); creditor days (norm ≤30); cash coverage months (norm 1–3); UIFW as % of opex (red flag, provisional threshold); service-access % (context).

## 4. API (Backend → Frontend)

All JSON. Base `/api`. Codes case-insensitive.

| Route | Returns |
|---|---|
| `GET /api/health` | `{status, db_built_at, data_year, municipality_count, active_count}` |
| `GET /api/meta` | `{data_year, years_available, provenance: [...], ratio_defs: [...], peer_groups: [...], provisional_notice}` |
| `GET /api/municipalities?q=&province=&category=&miif=&peer_group=&status=active` | `[{code, name, province, category, miif_category, peer_group_id, peer_group_label, population_2022, households_2022, area_km2, density_per_km2, growth_rate, flag_count, data_completeness}]` |
| `GET /api/municipalities/{code}` | `{entity: {...all municipalities.csv fields, peer_group_id, peer_group_label, peer_basis}, ratios: [{ratio_id, label, unit, family, value, status, peer: {n,p25,median,p75,min,max}, peer_position, robust_z, norm_low, norm_high, norm_source, norm_gap, provisional}], flags: [...], audit_opinions: [...], missing: [...], peers: [{code,name,population_2022,area_km2}]}` |
| `GET /api/peer-groups` | `[{peer_group_id,label,description,member_count,rule}]` |
| `GET /api/peer-groups/{id}` | `{group, members: [...], stats: [{ratio_id,label,unit,n,p25,median,p75,min,max}]}` |
| `GET /api/flags?ratio_id=&flag_type=&province=&peer_group=&min_severity=&limit=` | `[{code,name,province,peer_group_label,ratio_id,ratio_label,flag_type,value,peer_median,severity,message,provisional}]` sorted by severity desc |
| `GET /api/missing-data` | rows of missing_data_log |
| `GET /api/ratios/{ratio_id}/distribution?peer_group=` | `[{code,name,value,peer_group_id}]` for scatter/strip plots |

Errors: 404 `{detail}` for unknown code/group/ratio. CORS open for localhost:3000 in dev.

## 5. UI (Frontend)

Default selection **Bergrivier (WC013)**. Views: (1) Municipality profile — header with demand profile (population, households, area, density, growth, MIIF, peer group + why), ratio cards/rows each showing value vs peer p25–median–p75 range bar (box/strip), Treasury norm band where defined, peer percentile, "no data" states, provisional badges; (2) Peer group view — members table + stats; (3) National flags table — sortable/filterable; (4) Data & methodology page — provenance table, missing-data log, provisional notice. Mubesko-neutral, professional styling; no fabricated numbers anywhere.
