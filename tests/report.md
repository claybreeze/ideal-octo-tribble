# QA Test Report — Phase 0 Municipal Benchmark Model

**Date:** 2026-12-09 · **Branch:** `feature/phase0-benchmark-pilot` · **Data year:** FY2024/25 (audited actuals), Census 2022

## 1. Result

```
python -m pytest tests -q
208 passed, 2 warnings in 28.81s
```

| Test file | Tests | Pass | Fail | Covers |
|---|---|---|---|---|
| test_model_core.py | 13 | 13 | 0 | Model core on synthetic fixtures (group minimum, determinism, missing inputs, continuity, norm-gap maths) |
| test_api_smoke.py | 10 | 10 | 0 | API routes on a synthetic fixture DB |
| test_data_parsing.py | 52 | 52 | 0 | Number parsing, Census fact-sheet parsing (real PDF), own-geography area extraction, district area = sum of locals, name matching, Treasury helpers, Wikipedia parse |
| test_reconciliation.py | 28 | 28 | 0 | 257 active (8 A / 205 B / 44 C); full census + area coverage; every gap logged (0 silent gaps); provenance complete |
| test_peer_groups.py | 14 | 14 | 0 | Real data: every entity grouped, all groups ≥ 8 (smallest 15), deterministic, tiers never mixed |
| test_scoring_rules.py | 48 | 48 | 0 | context.md §2.8 rules: continuous scoring (no cliffs), missing ≠ pass, norms equal Circular 71 values and never stricter, cash > 3 months never penalised, provisional labelling |
| test_api_integration.py | 37 | 37 | 0 | Every route on the real DB; filters; 404s; no NaN/Infinity in any JSON; red flags sorted first |
| test_end_to_end.py | 6 | 6 | 0 | Starts `python run.py`, real HTTP to :3000 (API, UI, JS/CSS bundle, SPA paths, path-traversal blocked), stops server |
| **Total** | **208** | **208** | **0** | |

The 2 warnings are deprecation notices from libraries (Starlette TestClient / pytest), not from project code. The React components have no JS unit tests; the UI was checked in a browser (Bergrivier profile renders fully, 0 console errors).

## 2. Manual spot-checks against independent sources

Values were re-fetched directly (not through the pipeline): the Stats SA PDF, live Municipal Money profile pages, the live Wikipedia list, and live Treasury `incexp_v2` queries (items 4400 total operating expenditure, 3100 employee-related costs, FY2025, AUDA).

| Municipality | Field | App | Independent source | Match |
|---|---|---|---|---|
| WC013 Bergrivier (B3) | Population 2011 / 2022 | 61,897 / 70,276 | Stats SA Census 2022 fact sheet: same; Wikipedia 2022: same | ✅ |
| WC013 | Growth 2011–22 | 1.2% p.a. | Stats SA: 1.2% | ✅ |
| WC013 | Area | 4,409.46 km² | Municipal Money: 4,409.46; Wikipedia: 4,407 (0.06%) | ✅ |
| WC013 | FY2025 opex / employee costs | R659,642,353 / R186,726,351 | Treasury API: same | ✅ |
| CPT Cape Town (A) | Population 2011 / 2022 | 3,740,031 / 4,772,846 | Stats SA: same | ✅ |
| CPT | Area | 2,446.43 km² | Municipal Money: same; Wikipedia 2,440.6 (0.24%) | ✅ |
| CPT | FY2025 opex / employee costs | R63.94bn / R18.64bn | Treasury API: same | ✅ |
| KZN286 Nkandla (B4) | Population 2011 / 2022 | 114,416 / 108,896 | Stats SA: same | ✅ |
| KZN286 | Area | 1,830.13 km² | Municipal Money: same; Wikipedia 1,827.6 (0.14%) | ✅ |
| KZN286 | FY2025 opex / employee costs | R209.3m / R76.0m | Treasury API: same | ✅ |
| DC1 West Coast (C1) | Population 2011 / 2022 | 391,766 / 497,394 | Stats SA: same | ✅ |
| DC1 | Area | 31,140.26 km² (sum of 5 locals) | Wikipedia 31,119.3 (0.07%). Municipal Money's district page shows 3,130 km², which is wrong; the workaround is confirmed | ✅ |
| DC1 | FY2025 opex / employee costs | R556.5m / R255.0m | Treasury API: same | ✅ |

**All 21 comparisons match.** Sources: [Stats SA Census 2022 Municipal Fact Sheet](https://census.statssa.gov.za/assets/documents/2022/Census_2022_Municipal_factsheet-Web.pdf) · [Municipal Money](https://municipalmoney.gov.za/) · [Treasury API](https://municipaldata.treasury.gov.za/api/cubes/incexp_v2) · [Wikipedia list](https://en.wikipedia.org/wiki/List_of_municipalities_in_South_Africa)

## 3. Peer-group sanity notes

- **Bergrivier** is in *B3 small towns · larger · lower-density* (26 members: population 67k–189k, density 3–26/km²). Peers such as Matzikama, Hessequa, Langeberg, Witzenberg and Nama Khoi are plausible. Bergrivier sits at the small end on population.
- **Cape Town** is in the 8-metro group. Buffalo City is much smaller, but there are only 8 metros, so this is by design.
- **Nkandla** is in *B4 rural · smaller · higher-density* (15 members). Ntabankulu, Maphumulo, Ndwedwe and Jozini are plausible peers.
- **West Coast DC1** is in the C1 group (23 districts). Districts are split only by water-services-authority status, so dense Sedibeng and sparse Central Karoo share a group. Per-km² ratios are weak for districts.

## 4. Issues found and their status

| # | Issue | Status |
|---|---|---|
| O1 | `/api/flags` sorted by "severity", which mixes units (days, percentage points, \|z\|). This pushed the 13 adverse/disclaimer audit red flags below rank 840, out of the default list | **Fixed.** Red flags are now listed first, and the UI loads all flags |
| O4 | Peer-basis wording read "density lower density than…" | **Fixed** (`src/model/peers.py`) |
| O5 | Profile said "Outside norm by 2.6%" where percentage points were meant | **Fixed** (`src/components/Profile.jsx`) |
| O6 | Missing `/assets/*` files returned the app page instead of 404 | **Fixed** (`src/api/main.py`) |
| O10 | Circular 71 check: the remuneration ratio used employee costs only, but the circular's formula is employee-related costs **plus councillors' remuneration** | **Fixed** (`src/model/benchmark.py`, `ratio_specs.py`). Flags overall 1,330 → 1,334; Bergrivier 28.3% → 29.5% (inside the 25–40% norm) |
| — | Model dropped all UIFW values (found in live review) | **Fixed** before QA |
| — | Cash coverage above 3 months was flagged as a breach | **Fixed** before QA (norm applied as a minimum of 1 month) |
| — | Fixed 1% UIFW red flag flagged 216 of 257 municipalities | **Removed** before QA; UIFW is peer-relative only until the Treasury basis is confirmed |
| O2 | Debtor-days and R&M norm flags don't discriminate: every municipality with data exceeds 30 debtor days (median 662), and 226/247 are below 8% R&M | **Open, needs a decision.** Both are already labelled Provisional. The public-data formulas differ from Circular 71 (gross not net debtors; R&M under-reported to Treasury) |
| O3 | No plausibility rule for capex: eThekwini FY2025 capex is R149bn against R61bn opex; DC38 capex is 13.5× opex; Nkandla 2.8× opex. All verified as published by Treasury | **Open.** These feed peer statistics and capex outlier flags |
| O7 | Census parser would mis-join a wrapped label that continues in capitals | Open, low. The real PDF is unaffected (all 257 parse) |
| O9 | Peer groups are demographic only, so the metro and district groups are wide | By design for Phase 0 |

## 5. Known limitations (not defects)

- No public headcount, organogram, network length or asset-register data. Employee cost is a **staffing proxy**.
- Census 2022 population is the denominator for FY2025 spend.
- The Circular 71 norms were checked against the circular itself on 2026-12-09, and all five values match. The remuneration formula was corrected to include councillor pay (see O10).
- No back-testing against outcomes (audit results, financial distress) yet.
