# Municipal Benchmark Model — Phase 0 prototype

Benchmarks all 257 South African municipalities against population-, area-, density- and growth-based peer groups, using public data only (National Treasury Municipal Money, Stats SA Census 2022, Municipal Demarcation Board boundaries).

## Run

```
pip install -r requirements.txt
python run.py
```

Open http://localhost:3000. The first run builds the SQLite database and the React frontend (it needs Node.js and npm).

- Refresh the source data: `python -m src.data.pipeline --refresh`, then `python -m src.data.reconcile`
- Run the tests: `python -m pytest tests -q`
- Dev mode: `python run.py --dev` (API on :8000) and `npm run dev` (UI on :3000)

## Docs

- `docs/build_summary.md`: what was built, the decisions taken, and open items
- `docs/data_sources.md`: provenance and caveats for every source
- `docs/model_method.md`: peer grouping, ratios, norms and scoring
- `docs/contracts.md`: the data, model and API contracts
- `docs/reference/`: MFMA Circular 71 (17 January 2014) and its Annexure 1, the source of every Treasury norm
- `tests/report.md`: QA results and the manual spot-checks
- `context.md`: project background
