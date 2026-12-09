# Model method — Phase 0 municipal benchmark

Audience: a CA(SA) reviewer. Everything here is implemented in `src/model/` and is deterministic: the same inputs always give the same groups, ratios and scores. Public entry point: `build_benchmark(municipalities, financials, audit, year=None)`.

## 1. What the model does

For every **active** municipality it (1) places it in a peer group of similar municipalities, (2) computes a set of ratios normalised for population, households and land area, (3) shows where it sits among its peers, and (4) raises flags. It never produces a single "index" or maturity score, and nothing is banded.

Nico's thesis drives the design: population and geography come first, so spend and infrastructure are always expressed per resident, per household or per km², and peers are chosen on population, area/density and growth.

## 2. Peer groups ("family groups")

Idea borrowed from Scotland's LGBF family groups, anchored on the MIIF categories.

1. **Start from MIIF category.** A (metros) = one group. C1 and C2 (districts) = one group each, so district comparisons follow water-services-authority status. No further splitting of A or C.
2. **Refine B1–B4 by median splits**, in this order: log population, then log density (population / land area), then population growth 2011–22. Each split is at the tier median; a split is made only if both halves keep at least **15** members. Maximum three levels (up to 8 groups per tier). Ties at the median go to the lower half.
3. **Minimum 8 members.** A group below 8 is merged into its nearest neighbour (same tier first, otherwise the adjacent tier; nearest by median log population). The label and `peer_basis` say when this happened.
4. **Missing data.** A municipality missing population or area (or growth) cannot be placed on that split; it follows the larger half and its `peer_basis` states "assigned by MIIF category only". A blank MIIF category is inferred (category A → A; B → nearest B tier by population; C → nearest district tier) and the note is in `peer_basis`.
5. **Only `status = active` entities enter peer groups and statistics.** Disestablished entities appear in `entities` with no group.

Labels read like "B3 small towns · smaller · lower-density · faster-growing". The words are relative to the MIIF tier median, and `rule` / `description` give the exact cut-offs and the population and density ranges in the group.

Why median splits rather than clustering: any reviewer can reproduce a cut-off by hand, and the groups cannot move because of an algorithm's random start.

## 3. Ratios

Year: default is the latest financial year-end that has `total_operating_expenditure` for at least 80% of active municipalities. One year is used for everyone; a missing input gives status `missing_input` (never a pass, never scored). Zero denominator gives `zero_denominator`. Census-based ratios carry year 2022. Per-resident ratios always use the 2022 Census population.

Direction: `higher_better`, `lower_better`, `norm_band` (Treasury band) or `context` (informational; no judgement).

| Ratio | Formula | Unit | Direction | Norm and source |
|---|---|---|---|---|
| population, households, area_km2, density, growth | Census 2022 / MDB area (households = population / average household size) | residents, households, km², per km², % p.a. | context | none |
| opex_per_capita / _per_household / _per_km2 | total operating expenditure / population (households, km²) | R | context | none |
| revenue_per_capita | total operating revenue / population | R per resident | context | none |
| councillor_cost_per_capita | councillor remuneration / population | R per resident | context | none |
| employee_cost_per_capita / _per_household | employee-related costs / population (households) | R | context | none. **Staffing proxy**: no public headcount exists |
| employee_cost_pct_opex | (employee-related costs + councillor remuneration) / total operating expenditure × 100 | % | norm_band | 25%–40%, Circular 71 §2D.3 "Remuneration (Employee Related Costs and Councillors' Remuneration)". Matches the circular's formula |
| rm_pct_ppe | repairs and maintenance / PPE carrying value × 100 | % | higher_better | 8%, Circular 71 §1A.3 (the circular only names "a ratio below the norm" as a weakness, so only a shortfall is a gap). Provisional: circular base includes investment property, and public R&M is under-reported |
| rm_per_km2, capex_per_capita, capex_per_km2, ppe_per_capita | as named | R | context | none |
| own_revenue_share | (property rates + service charges) / total operating revenue × 100 | % | higher_better | none |
| grant_dependency | transfers and subsidies / total operating revenue × 100 | % | context | none |
| debtor_days | consumer debtors (gross) / (property rates + service charges) × 365 | days | norm_band | ≤30 days, Circular 71 §1B.3 "Net Debtors Days" = ((gross debtors − bad debt provision) / billed revenue) × 365. Provisional: we use gross debtors (no provision deducted), so days are overstated |
| creditor_days | trade creditors / (opex − employee costs − councillor remuneration) × 365 | days | norm_band | ≤30 days, Circular 71 §2D.1 "Creditors Payment Period (Trade Creditors)" = trade creditors / credit purchases (operating and capital) × 365. Provisional: credit purchases are approximated by opex less remuneration; capital purchases are not included |
| cash_coverage_months | cash and equivalents / (total operating expenditure / 12) | months | norm_band | 1–3 months, Circular 71 §1C.1 "Cash/Cost Coverage Ratio (Excluding Unspent Conditional Grants)" — applied as a minimum of 1 month only: the circular names only "a ratio below the norm" as a risk and says more cash reserves mean lower risk, so holding more than 3 months is not penalised. Provisional: cannot exclude unspent conditional grants or non-cash costs |
| uifw_pct_opex | UIFW expenditure / total operating expenditure × 100 | % | lower_better | Circular 71 §2D.2 sets a norm of 0% ("the net amount after condonement should be used"). Not applied in Phase 0: peer comparison only, no fixed line (see note below) |
| pct_piped_water, pct_flush_toilet, pct_refuse_weekly, pct_electricity | Stats SA Census 2022 | % | context | none |

Norms are never made stricter than the circular: one-sided norms (≤30 days, ≥8%) only count the side the circular names. All five norms were checked on 2026-12-09 against the circular itself (MFMA Circular No. 71, 17 January 2014, and its Annexure 1, from the Treasury MFMA Circulars page). The values match. One formula was corrected as a result: the remuneration ratio now includes councillor remuneration, as the circular specifies.

## 4. Scoring (all continuous)

Computed only among valid peers in the same group, and only where at least 5 valid values exist.

- **peer_position**: interpolated percentile, 0–100. The i-th smallest of n values sits at (i+0.5)/n; values between data points are interpolated linearly, so a small change in a ratio gives a small change in position. Raw rank, not "goodness": high means high value.
- **robust_z** = (value − peer median) / (IQR / 1.349). The 1.349 makes it comparable to a standard z-score for normal data but it is not distorted by one extreme municipality. If the IQR is zero the scale falls back to MAD × 1.4826, then standard deviation; if peers have no spread at all, z is 0 at the median and blank otherwise.
- **norm_gap**: distance outside the Treasury band in the ratio's own unit (percentage points, days, months). 0 inside the band, blank where there is no norm.

## 5. Flags

| Flag | Rule | Severity | Provisional? |
|---|---|---|---|
| peer_outlier_high / low | \|robust z\| ≥ 2 (not for demand or service-access context ratios) | \|robust z\| | Yes (the threshold is conventional, not statutory) |
| outside_treasury_norm | norm_gap > 0 | norm_gap (ratio's unit; compare within a ratio, not across) | Same as the norm (see table) |
| red_flag: audit opinion | latest opinion (not later than the model year) is adverse or disclaimer | fixed 3.0 | No (AGSA fact) |

Messages are plain English and state the value, the peer median and the threshold used, e.g. "Employee costs per resident stands at R2,140, 2.6× the peer median of R820 (robust z = +2.4; provisional peer-outlier threshold |z| ≥ 2). Employee cost is a staffing proxy: there is no public headcount data." A flag is a prompt to investigate, not a finding.

## 6. How this avoids the flaws in the existing MPI tool

1. *Asserted weights*: there are no weights and no composite index.
2. *"Not applicable" = full marks / "not provided" = 50%*: missing input is `missing_input`, excluded from peer statistics and shown as "no data".
3. *Thresholds stricter than Treasury*: norms are only those of Circular 71, one-sided where the circular is one-sided; anything else is labelled provisional.
4. *Missing SA red flags*: UIFW is benchmarked against peers and adverse/disclaimer audit opinions are red flags. Consumer debtor days are included. Eskom and water-board arrears are not yet in the data (limitation).
5. *Cliff-effect bands*: percentile, z and norm gap are continuous; tests check continuity.
6. *No validation*: not solved in Phase 0 (see limitations); flags are labelled provisional until back-tested against audit outcomes.
7. *Reporting burden*: only public National Treasury and Stats SA data is used.
8. *Conflict of interest*: this module only diagnoses; it contains no remedy or advisory logic.

## 7. Limitations

- No headcount, organogram, network length or asset register in public data: employee cost is a proxy and infrastructure ratios use PPE carrying value (accounting value, not condition or replacement cost).
- Population is Census 2022 for all years; for FY2023–25 this is a moderate mismatch. Growth is Stats SA's 2011–22 rate.
- Per-km² ratios penalise large sparse areas by construction; read them next to density.
- UIFW: a municipality with no UIFW row is `missing_input`, not zero. If the data layer omits zeros, UIFW will show many missing values.
- Ratios depend on mSCOA item mappings in the data layer; the 2023 item restructure is the largest risk to comparability across years.
- UIFW basis unconfirmed: on real data the Treasury `uifwexp` cube gives a peer median of ~17% of opex (max >180%), consistent with many municipalities reporting cumulative closing balances rather than amounts incurred in the year; the cube does not state which. A fixed red-flag % was therefore removed (it flagged ~85% of municipalities); UIFW is judged against peers only until the basis is confirmed.
- Peer outlier thresholds are provisional; peer-group cut-offs (15-member split floor, 8-member minimum) are design choices, not statutory.
- Not back-tested against audit outcomes or financial distress.
