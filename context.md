# Mubesko MOP — Municipal Benchmark Model: Project Context

**Purpose of this file:** Hand-off context for a Claude Code session beginning the pilot build. Read this fully before writing any code. It carries forward everything established in the planning conversation that preceded this build: who the client is, what data exists, what's been researched on the market, and what the critique of the existing tools says to avoid repeating.

---

## 1. Background — Who and Why

**Levi** (the user) has a BCom in Economics and is joining **Mubesko Africa**, a Bellville-based municipal finance, asset-accounting and forensics consultancy in South Africa, to help build and deploy a **municipal benchmarking model** for South African local government.

**Nico de Kock**, CA(SA), is Managing Director of Mubesko Africa. He is the client/product owner for this build. His thesis, stated directly on 2026-11-05:

> There is no meaningful benchmark for municipalities today. The current status quo looks at existing infrastructure (roads, pipes, etc.), assesses condition (RUL and financial relationships), and decides where to act — but it never asks **whether the infrastructure and establishment were ever the right size for the population and geography they serve.** Nico believes the two greatest benchmark drivers should be **population size and geographical size**, with municipal requirements calculated from those first, then infrastructure and staffing benchmarked against that calculated requirement. Growth rate and other economic drivers likely matter too but are unconfirmed.

He also mentioned a possible joint venture, "**Mubesko Innovations**," with a South African civil-engineer-turned-AI-entrepreneur contact (unnamed, Oxford-educated), leveraging Mubesko's municipal client relationships.

**This is the gap our model needs to fill**: existing tools (see Section 4) measure institutional maturity or financial health, but none normalize for demand (population, households, area, density, growth).

---

## 2. Source Documents Already Ingested (06/11/2026 data pack)

Nine files were received from Nico on 06/11/2026, seven distinct (two pairs were exact duplicate copies). Full analysis lives in the Obsidian Brain vault at `Mubesko/Nico's Benchmark Model.md` — summarized here:

### 2.1 Municipal Professionalisation Index (MPI) — Assessment Tool v5 (Ignite Advisory)
The existing/draft benchmarking instrument. Structure:
- **10 weighted domains** (Professional & Ethical Leadership 12%, Staff Professionalisation 18%, Financial Management 15%, Leadership & Staff Performance 10%, Political Governance 8%, IDP Quality 12%, Innovation/Digital 6%, **Municipal Optimisation 8%**, Service Delivery/Circular 88 7%, Accountability 4%).
- **117 assessment criteria**, 36 marked as critical controls (fail below rating 2 = automatic critical gap regardless of aggregate score).
- **44 National Benchmark indicators (NB01–NB44)**: objective, quantitative, each with a direction (higher/lower/direct-is-better) and 4-level thresholds.
- **27 quantitative MOP measures (M01–M27)**: formulas, units, thresholds, covering Right Size, People & Productivity, Process, Delegation, Data, Assets, SCM, Benefits, Public Value.
- Peer groups: **MIIF categories** — A (metro), B1 (secondary city), B2 (large-town local), B3 (small-town local), B4 (rural local), C1 (district, not WSA), C2 (district, WSA).
- Scoring: 0–4 rating × evidence multiplier (Verified 100%, Partial 75%, Not provided 50%, N/A 100%). Maturity bands: Foundational <40, Developing 40–54.9, Defined 55–69.9, Professional 70–84.9, Leading ≥85.
- **No thresholds are yet calibrated by peer group** — every row says "All / calibrate by peer group." This is a core gap our model should fill with real data.

### 2.2 MPI Comprehensive (Indicator Register)
The full indicator dictionary behind v5: **445 indicators** across the same 10 domains (Finance 72, Staff 61, **Optimisation 58**, Digital 44, Service Delivery 40, IDP 38, Accountability 35, Political 34, Leadership 32, Performance 31). Entirely empty — a framework with no data. 435 Core Scored, 10 Critical Flag/Supporting (misconduct, fraud, litigation, going-concern).

The 58 Optimisation indicators span 5 themes: operating model/org design, process optimisation, productivity/cost efficiency, data-led optimisation, service-model optimisation. **Two of them are explicitly "peer cost benchmark" and "peer productivity benchmark" — i.e., the comparative layer Nico wants is already anticipated in the design, just never built.**

### 2.3 Ignite Issue Log (software change register)
A 901-hour change/defect log for the **Ignite** performance-management platform (likely the existing SA municipal PMS software — confirmed in use at Saldanha Bay per public mSCOA roadmap doc). Modules: Universal rules, Home page, Tickets, My Profile, TL SDBIP, MYOS (Multi-Year Org Scorecard), Integration Hub, ORG SDBIP, Module Config, User Management, Service Areas, Finances, System Job Log. 14 newer defects unestimated, several are data-integrity bugs (date fields off by one day, KPIs save without an owner, Circular 88 can't reopen once finalized). **Open question for Nico: is this our platform, a partner's, or irrelevant to this build?**

### 2.4 MSP Framework, Aug 2026 (143pp, Western Cape DLG)
Framework for Municipal Shared Partnerships — municipalities pooling functions (informal co-op, formal IMC, Cluster MSPs, District Shared Partnerships, autonomous entities, public-private). Five-phase method: readiness → feasibility → design → implementation → optimisation. This is the **"solution" layer**: once our benchmark model finds an undersized or duplicated function, MSP typologies are the menu of remedies. Flagged issue: claims ≥25% savings but its own worked example only achieves 21%, with year-1 net negative after implementation cost.

### 2.5 Professionalisation CoGTA Deck (29 slides)
A funding pitch: 5-year national programme (2026–2031), Year 1 budget ~R4.25m, of which R2.4m (56%) is a 3-municipality MOP pilot. MOP dashboards appear in Year 3, optimisation modeling in Year 4 — i.e. **the national programme timeline assumes a MOP tool will exist and be proven well before Year 4.** This is a market/funding signal, not something our build depends on directly.

### 2.6 Podcast script ("The Municipal Professional")
Messaging material — optimisation isn't cost-cutting, biggest inefficiencies sit in revenue-to-cash, employee-cost model, deferred maintenance, procurement. Cites AGSA: <40 of 257 municipalities had clean audits (verify current year before quoting externally).

### 2.7 Whiteboard sketch (Nico, Afrikaans)
The clearest statement of the model's intended architecture:
`municipal level (DM/LM/M/SC) → function (HR, Engineering, IT...) → legislative/measuring instruments (circulars, regs, acts) → data (what/how/when) → data validation → ratios → norms → index → implications → root cause → solution`

**Critical gap in the sketch: no box for demand (population/households/area/network length).** That absence is precisely what this build adds.

### 2.8 Critique delivered to Nico/Levi (prior session)
Key defects flagged in the existing MPI tool that our model must NOT repeat:
1. Domain weights are asserted, not empirically justified or back-tested.
2. Evidence multiplier lets "Not applicable" = 100% and "Not provided" = 50% — invites gaming.
3. Some thresholds are *stricter* than statutory Treasury norms (e.g., employee cost ≤30% of opex vs Treasury's 25–40% range) — unfairly penalizes compliant municipalities.
4. Missing core SA red-flag indicators: UIFW (unauthorised/irregular/fruitless/wasteful expenditure), Eskom/water-board arrears, consumer debtor days.
5. Cliff-effect banded scoring (interpolate instead).
6. No validation against actual outcomes (clean audits, financial health).
7. Reporting burden risk — small B4 municipalities can't sustain 117+ criteria on top of existing statutory returns (Circular 88, Section 71, AGSA, MDB). **Our model should prioritize re-using data municipalities already submit, not creating new return burden.**
8. Conflict of interest risk if the same entity designs the measure, sells the platform, and sells the remedy — needs independence/firewall thinking even if just architecturally (clear separation of diagnostic vs advisory modules).

---

## 3. Market Research — What Exists, What to Borrow

| Product/Framework | What it does | What to take from it |
|---|---|---|
| **BCX SOLAR ERP** | SA municipal FMS; SDBIP upload/audit for one municipality | Nothing to replicate — in-house only, no comparison |
| **Ignite (Action Assist)** | SA municipal PMS, in use at Saldanha Bay etc. | Confirm relationship to our build with Nico |
| **Municipal Money** (National Treasury + OpenUp) | Free, public JSON API — 18 years of financial data (FY2008/09–2025/26), 292 municipalities, Section 71 data (signed off by MM/CFO) | **Primary data backbone for our prototype.** `https://municipaldata.treasury.gov.za/api/cubes/*` |
| **Ratings Afrika MFSI** | Annual financial sustainability index, ~128 largest municipalities + metros, 6 criteria (operating performance, liquidity, debt, budget, affordability, infrastructure) | Finance-only; excludes small B3/B4s — our model should cover the gap. Methodology worth studying for the financial-sustainability sub-score. |
| **Western Cape DLG Municipal Data Hub tender** (Nov 2026) | SharePoint-based hub ingesting Circular 88 data, auto maturity assessments, support plans, for 30 WC municipalities | Direct adjacent/competing initiative — ask Nico if Mubesko bid |
| **Envisio** | US/Canada strategy & performance SaaS, 170+ cities, integrates with Polco/GPAL measure library | Good UX/workflow reference; NOT SA-specific, irrelevant legislation |
| **ClearPoint Strategy** | Competitor to Envisio; publishes own platform data showing **76.3% of metric owners never update their data** | **Design lesson: minimize manual data entry. Automate ingestion wherever a public/API source exists.** |
| **Scotland LGBF** (Local Government Benchmarking Framework, run by Improvement Service) | Statutory since 2011; groups all 32 councils into **"family groups"** by population, deprivation, urban/rural type; two family-group sets (People's Services, Corporate Services) | **Closest existing precedent to Nico's population+geography peer-grouping idea.** Directly informs our Phase 0 family-group logic. |
| **MBNCanada** | 16-municipality consortium, 750 measures in 4 categories: community impact, service level, efficiency, customer service | Cleaner measure taxonomy than MPI's 10 domains — consider for v2 |
| **MIIF** (Municipal Infrastructure Investment Framework) | National framework (CoGTA) estimating infrastructure funding need; source of the A/B1-B4/C1-C2 peer categories | Use its category codes as our baseline peer tier; our population/area model should *refine*, not replace, MIIF tiers |

**Conclusion reached with Nico/Levi:** build our own system rather than buy SaaS — no overseas platform has SA legislation, SA peer logic, or free public SA data built in. Phased plan agreed:

- **Phase 0 (4–6 weeks target):** Prototype on public data only — ingest Municipal Money + Stats SA census for all 257 municipalities, build population/area/density-based peer "family groups," show any municipality against its peers. No municipal cooperation required. **This is the scope of the Claude Code pilot build.**
- **Phase 1:** Pilot with Bergrivier (Mubesko's existing asset-management client, see below) or the CoGTA MOP's 3 pilot municipalities, adding HR/asset/operational data + the MPI assessment layer.
- **Phase 2:** Multi-municipality platform; decide relationship to Ignite.

---

## 4. Existing Mubesko Context (from the Obsidian Brain vault)

- **Bergrivier Municipality**: Mubesko holds a 3-year asset-management technical support contract (1 July 2026 – 30 June 2029), rates-based, no published value. Levi's first live Mubesko project is a water-supply asset model/dashboard for Bergrivier (CIDMS-aligned; latest version ~3,825 components, CRC ≈ R425.3m). This is Mubesko's "home" municipality for any worked examples — use it as the illustrative case in dashboards.
- Mubesko's three service lines: Financial Management & Accounting, **Asset Accounting & Modelling** (incl. GIS, condition assessment, mSCOA/GRAP compliance), Forensic Examination.
- Key Mubesko people: Nico de Kock (MD, CA(SA)), Johan Jansen (COO), **Nicky Dannewitz** (Senior Manager, Asset Division, Pr Tech Eng — likely best source for infrastructure/condition data methodology), Smartryk Calitz (Head of Forensics).

---

## 5. Reference definitions (for anyone picking this file up cold)

- **SDBIP** — Service Delivery and Budget Implementation Plan: a municipality's annual action plan turning its budget + IDP into monthly financial targets and quarterly service-delivery KPIs. Required under MFMA s53. Has a "top layer" (council-level) and departmental layer.
- **MIIF** — Municipal Infrastructure Investment Framework: national framework that produced the A/B1–B4/C1–C2 municipal peer categories now used across SA local-government benchmarking (A = metro, B1 = secondary city, B2 = large-town local, B3 = small-town local, B4 = rural local, C1 = district non-WSA, C2 = district WSA/water-services authority).
- **Circular 88** (MFMA) — National Treasury's standardized municipal performance-indicator set, used to align IDP/budget/SDBIP/annual-report reporting.
- **mSCOA** — Municipal Standard Chart of Accounts, the standardized financial classification all municipalities must use (relevant to how Municipal Money / Section 71 data is structured).
- **GRAP** — Generally Recognised Accounting Practice, SA public-sector accounting standards (relevant to asset-register/CRC data).
- **CRC** — Current Replacement Cost (asset valuation term, relevant to Bergrivier data and infrastructure-need modeling).
- **CIDMS** — City/Comprehensive Infrastructure Delivery Management System (asset lifecycle framework Nicky Dannewitz works in).

---

## 6. What the pilot build must NOT do

- Do not invent or hard-code municipal data that should come from a public source — pull it live or cache it with clear provenance.
- Do not replicate the MPI's scoring flaws (Section 2.8) in any new scoring logic we write.
- Do not assume access to Ignite, Mubesko's internal systems, or any municipality-supplied data (HR, payroll, assets) in Phase 0 — public data only.
- Do not fabricate example figures in the dashboard; use real pulled data, with Bergrivier highlighted as the illustrative "home" municipality once real data is loaded.

---

## 7. Open questions for Nico (carry forward, don't block the pilot on them)

1. Who is the primary user: municipalities themselves, Mubesko consultants, or provinces/CoGTA?
2. Should this integrate with Ignite, sit alongside it, or compete with it?
3. Did Mubesko bid on the Western Cape DLG Municipal Data Hub tender (closed 20 Nov 2026)?
4. What data can real pilot municipalities actually supply, and on what timeline?
5. Is growth rate / economic base (GVA per capita) confirmed as a model input, or still just Levi's hypothesis?
