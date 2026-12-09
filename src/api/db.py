"""Build the SQLite database that the API reads from.

Inputs : data/processed/*.csv and data/provenance.json
Process: runs the model (src.model.build_benchmark) and stores every
         BenchmarkResult DataFrame as a table, plus the raw inputs and a
         small `meta` table.
Output : data/benchmark.db (gitignored)

CLI: python -m src.api.db --rebuild
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = ROOT / "data" / "processed"
PROVENANCE_PATH = ROOT / "data" / "provenance.json"
DB_PATH = ROOT / "data" / "benchmark.db"
MODEL_DIR = ROOT / "src" / "model"

RESULT_TABLES = ["entities", "peer_groups", "ratios", "ratio_defs",
                 "peer_stats", "scores", "flags"]


def _read_csv(path: Path, **kw) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, **kw)


def input_files(processed_dir: Path = PROCESSED_DIR,
                provenance_path: Path = PROVENANCE_PATH) -> list[Path]:
    files = sorted(Path(processed_dir).glob("*.csv"))
    if Path(provenance_path).exists():
        files.append(Path(provenance_path))
    if MODEL_DIR.exists():  # a model change should also trigger a rebuild
        files += sorted(MODEL_DIR.glob("*.py"))
    return files


def is_stale(db_path: Path = DB_PATH, processed_dir: Path = PROCESSED_DIR,
             provenance_path: Path = PROVENANCE_PATH) -> bool:
    db_path = Path(db_path)
    if not db_path.exists():
        return True
    db_mtime = db_path.stat().st_mtime
    return any(f.stat().st_mtime > db_mtime
               for f in input_files(processed_dir, provenance_path))


def _default_builder() -> Callable:
    from src.model import build_benchmark  # imported lazily: model may not exist yet
    return build_benchmark


def build_db(db_path: Path = DB_PATH, processed_dir: Path = PROCESSED_DIR,
             provenance_path: Path = PROVENANCE_PATH,
             builder: Optional[Callable] = None,
             year: Optional[int] = None) -> Path:
    """(Re)build the database from scratch. `builder` is injectable for tests."""
    db_path, processed_dir = Path(db_path), Path(processed_dir)
    builder = builder or _default_builder()

    muni = _read_csv(processed_dir / "municipalities.csv", keep_default_na=True)
    fin = _read_csv(processed_dir / "financials.csv")
    audit = _read_csv(processed_dir / "audit_opinions.csv")
    missing = _read_csv(processed_dir / "missing_data_log.csv")
    if muni.empty:
        raise FileNotFoundError(f"{processed_dir / 'municipalities.csv'} is missing or empty")

    result = builder(muni, fin, audit, year)

    provenance = []
    if Path(provenance_path).exists():
        provenance = json.loads(Path(provenance_path).read_text(encoding="utf-8"))

    tmp = db_path.with_suffix(".db.tmp")
    if tmp.exists():
        tmp.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(tmp)
    try:
        for name in RESULT_TABLES:
            df = getattr(result, name, None)
            if df is None:
                df = pd.DataFrame()
            df = df.copy()
            for c in df.columns:  # booleans -> 0/1 for sqlite
                if df[c].dtype == bool:
                    df[c] = df[c].astype(int)
            df.to_sql(name, con, index=False)
        muni.to_sql("municipalities", con, index=False)
        fin.to_sql("financials", con, index=False)
        audit.to_sql("audit_opinions", con, index=False)
        missing.to_sql("missing_data_log", con, index=False)

        data_year = year
        if data_year is None:
            ratios = getattr(result, "ratios", pd.DataFrame())
            if "year" in ratios and ratios["year"].notna().any():
                data_year = int(ratios["year"].dropna().max())
            elif not fin.empty:
                data_year = int(fin["financial_year_end"].max())
        years = sorted(int(y) for y in fin["financial_year_end"].dropna().unique()) \
            if "financial_year_end" in fin else []
        meta = {
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_year": "" if data_year is None else str(data_year),
            "years_available": json.dumps(years),
            "provenance": json.dumps(provenance),
        }
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        con.executemany("INSERT INTO meta VALUES (?, ?)", list(meta.items()))
        # indexes for the lookups the API does
        for stmt in [
            "CREATE INDEX ix_ent_code ON entities(demarcation_code)",
            "CREATE INDEX ix_ent_pg ON entities(peer_group_id)",
            "CREATE INDEX ix_rat ON ratios(demarcation_code, ratio_id)",
            "CREATE INDEX ix_sc ON scores(demarcation_code, ratio_id)",
            "CREATE INDEX ix_fl ON flags(demarcation_code)",
        ]:
            try:
                con.execute(stmt)
            except sqlite3.OperationalError:
                pass  # table lacks that column / is empty; API tolerates it
        con.commit()
    finally:
        con.close()
    if db_path.exists():
        db_path.unlink()
    tmp.replace(db_path)
    return db_path


def ensure_db(db_path: Path = DB_PATH, force: bool = False, **kw) -> Path:
    """Build the DB if missing/stale (or if force)."""
    if force or is_stale(db_path, kw.get("processed_dir", PROCESSED_DIR),
                         kw.get("provenance_path", PROVENANCE_PATH)):
        print(f"[db] building {db_path} ...")
        build_db(db_path, **kw)
        print("[db] done.")
    else:
        print(f"[db] {db_path} is up to date.")
    return Path(db_path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build data/benchmark.db")
    ap.add_argument("--rebuild", action="store_true", help="force a rebuild")
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    ensure_db(force=args.rebuild)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
