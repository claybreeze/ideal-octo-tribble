# Municipal Benchmark Model — Phase 0 Build Summary

**For:** Nico de Kock, Managing Director, Mubesko Africa · **Prepared by:** Levi Dannewitz · **Date:** 9 December 2026
**Status:** working prototype on public data only. Not for external distribution until the open items in §6 are resolved.

---

## 1. What was built

A working web application that benchmarks **all 257 South African municipalities** against peers of similar **population, land area, density and growth**. This is the demand-side normalisation that the existing MPI tool and the whiteboard model do not have. It needs no cooperation from municipalities: every number comes from a public source, and each value can be traced back to that source.

It runs locally at `http://localhost:3000` and has four views:

1. **Municipality profile** (defaults to Bergrivier). Shows the demand profile (population, households, area, density, growth) and the peer group, with a plain-English reason for the grouping. Each of 28 ratios is plotted against the peer group's range: the lowest-to-highest spread, the middle half of peers, the median, and the Treasury norm band where one exists. Also shows flags, audit opinions 2018–2025, the list of peers, and any data gaps for that municipality.
2. **Peer group view.** Members and per-ratio statistics for each of the 13 peer groups.
3. **National flags table.** All 1,334 flags, sortable and filterable by type, ratio, province, peer group and severity.
4. **Data & methodology.** The source of every dataset, the missing-data log, and which thresholds are provisional.

## 2. Data sources and why

| Data | Source | Why this source |
|---|---|---|
| Municipality register, MIIF category (A, B1–B4, C1, C2), financials FY2022/23–2024/25 (audited actuals), audit opinions 2018–2025, UIFW | National Treasury Municipal Money API (`municipaldata.treasury.gov.za`) | The official Section 71 / AFS-based data the municipalities themselves submit. Free, machine-readable, no new reporting burden (critique point 7) |
| Population 2011 & 2022, growth rate, household size, access to water / sanitation / refuse / electricity | Stats SA *Census 2022 Municipal Fact Sheet* (Report 03-01-82, revised) | The official census, on current (2022) boundaries for both years, so growth is like-for-like |
| Land area (km²) | Municipal Demarcation Board boundaries, as published on Municipal Money profile pages | The MDB is the boundary authority. District areas on those pages are wrong (West Coast shows 3,130 km² instead of about 31,000), so district area is calculated as the sum of its local municipalities |
| Cross-check only | Wikipedia's list of SA municipalities (citing Stats SA / MDB) | An independent check. All 257 populations agree; only 1 area differs by more than 2% (Sol Plaatje, 4.9%), and it is logged |

Households are calculated as population ÷ average household size and labelled "derived". Full provenance, retrieval dates and caveats are in `docs/data_sources.md` and on the app's methodology page.

**Traps found and handled:**
- Treasury's field named `area` is actually population.
- Treasury's line-item structure changed in 2023, so naive totals double-count. Specific item codes are used instead.
- Some audited capital figures are near zero, so a documented cash-flow fallback is used (28 municipality-years).
- Zero or negative balances are treated as "no data", not as perfect scores.

## 3. Key design decisions

**Peer grouping (the core idea).**
- **Starting point:** the MIIF category, then refinement in the spirit of Scotland's Local Government Benchmarking Framework "family groups".
- **How B1–B4 are split:** each local-municipality tier is split at its median population, then median density (and growth where the tier is big enough), as long as every resulting group keeps at least 15 members.
- **Metros and districts:** the 8 metros form one group, and districts are grouped by water-services-authority status (C1 vs C2).
- **Result:** 13 groups of 8–26 members. The method is deterministic, and each grouping can be explained in one sentence.
- **Example:** Bergrivier is in *"B3 small towns · larger · lower-density"* (26 municipalities, including Matzikama, Hessequa, Langeberg, Witzenberg and Nama Khoi).

**Ratios (28 per municipality, six families):**
- **Demand:** population, households, area, density, growth.
- **Spend:** per resident, household and km².
- **Staffing proxy:** employee cost per resident, and remuneration (employees plus councillors, as Circular 71 defines it) as a % of operating spend. There is no public headcount.
- **Infrastructure:** capex, R&M, PPE.
- **Financial health:** debtor and creditor days, cash coverage, own-revenue share, grant dependency, UIFW.
- **Service access:** the four census measures.

**Scoring avoids the MPI flaws identified in the critique.**

| MPI flaw | How this build handles it |
|---|---|
| Cliff-effect bands | Scores are continuous: an interpolated peer percentile and a "robust z-score" (distance from the peer median, scaled by the spread of the middle half of peers). Tests confirm a tiny change in a value never causes a jump in its score |
| "Not provided" or "N/A" scored as a pass | Missing data shows as **"No data"**. It is never scored, never counted in peer statistics, and always listed in the missing-data log |
| Thresholds stricter than Treasury | Only MFMA Circular 71 norms are used, at their published values. Where the circular gives a range but exceeding it is not a weakness (cash above 3 months), only the shortfall is flagged |
| Asserted weights | There is **no composite index or weighting** in Phase 0. Each ratio stands alone until weights can be justified against outcomes |
| Missing SA red flags | Debtor days, UIFW and AGSA adverse/disclaimer opinions are included. Eskom and water-board arrears are not yet available |

**Provisional items (labelled "Provisional" in the app):**
- The peer-outlier trigger (2 robust standard deviations from the peer median).
- All public-data approximations of the Circular 71 formulas: debtor days, creditor days, R&M %, cash coverage.
- The minimum group sizes (8 and 15).

## 4. How to run it

You need Python 3.11 or later and Node.js 18 or later. From the project folder:

```powershell
pip install -r requirements.txt
```
```powershell
python run.py
```

Then open `http://localhost:3000`. The first run builds the database and the web app automatically.

- **Refresh data from the sources:** `python -m src.data.pipeline --refresh`
- **Run the tests:** `python -m pytest tests -q`. The result is 208 passed; see `tests/report.md`.

## 5. Quality assurance

- 208 automated tests pass. They cover data parsing, reconciliation (all 257 present; 0 silent gaps), peer grouping, the scoring rules above, every API route, and a full start-up of the app.
- Bergrivier, Cape Town, Nkandla and West Coast District were hand-checked against Stats SA, Municipal Demarcation Board / Municipal Money and live Treasury data. **All 21 values match exactly.**

## 6. Open items that need a decision before external use

1. **Treasury norms: checked against Circular 71 (resolved).** All five values match the circular (remuneration 25–40%, R&M 8%, net debtor days 30, creditor days 30, cash 1–3 months). One fix followed: the remuneration ratio now includes councillors' pay, as the circular's formula does. The circular also sets other norms not yet used (for example capital spend at 10–20% of total spend, and UIFW at 0%); see items 3 and 4.
2. **Two norm checks currently flag almost everyone.**
   - **Debtor days:** all 190 municipalities with data exceed 30 days (median 662), because public data gives gross debtors and the circular uses debtors net of provision.
   - **R&M:** 226 of 247 are below 8%, mostly because municipalities report only part of their R&M to Treasury.
   - **Options:** keep them as provisional flags (current), show them as peer comparisons only, or rebuild the formulas once net-debtor data is available.
3. **The basis of UIFW is unclear.** The Treasury figures look like cumulative balances (peer median 17% of operating spend), not amounts incurred in the year. Circular 71 sets a norm of 0% and says to use "the net amount after condonement", that is, the amount not yet condoned, which is itself a balance. Applying the 0% norm would flag almost every municipality, so UIFW stays peer-only until a decision is made.
4. **Some capital-expenditure figures are implausible as published.** eThekwini FY2025 capex is R149bn against R61bn opex, and Nkandla's capex is 2.8× its opex. A plausibility rule is needed. Circular 71's capital-spend norm (capital expenditure at 10–20% of total operating plus capital expenditure) could serve as a reference point.
5. **Validation against outcomes.** Before any weighting or index, test which ratios actually predict audit outcomes and financial distress (critique point 6).

## 7. Explicitly out of scope for Phase 0

- Any municipality-supplied data (HR, payroll, organogram, asset registers, network lengths, condition data). That is Phase 1, with Bergrivier or the CoGTA pilot municipalities.
- The MPI assessment layer (117 criteria / 445 indicators), Ignite integration, and multi-user hosting.
- Root-cause and remedy modules (for example MSP typologies). These are kept architecturally separate from the diagnostic, given the conflict-of-interest point in the critique.
- A composite score or index.

**Questions carried forward to Nico:**
- Who is the primary user?
- What is the relationship to Ignite?
- Did Mubesko bid on the Western Cape DLG Data Hub tender?
- What data can pilot municipalities actually supply?
- Is growth or economic base (for example GVA per capita) confirmed as a model input?
