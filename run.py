"""One-command launcher.

    python run.py          build DB + frontend if needed, serve everything on http://localhost:3000
    python run.py --dev    API only on http://localhost:8000 (for `npm run dev`, Vite on :3000)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def say(msg: str) -> None:
    print(f"[run] {msg}", flush=True)


def build_frontend() -> None:
    if (ROOT / "dist" / "index.html").exists():
        say("Frontend already built (dist/). Delete dist/ to force a rebuild.")
        return
    npm = shutil.which("npm")
    if not (ROOT / "package.json").exists():
        say("No package.json yet - serving API only (frontend not built).")
        return
    if not npm:
        say("npm not found - serving API only. Install Node.js to build the UI.")
        return
    if not (ROOT / "node_modules").exists():
        say("Running npm install (first run only, may take a minute)...")
        if subprocess.run([npm, "install"], cwd=ROOT).returncode != 0:
            say("npm install failed - serving API only.")
            return
    say("Building frontend (npm run build)...")
    if subprocess.run([npm, "run", "build"], cwd=ROOT).returncode != 0:
        say("Frontend build failed - serving API only.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="API only on :8000 for Vite dev")
    ap.add_argument("--rebuild-db", action="store_true", help="force rebuild of data/benchmark.db")
    args = ap.parse_args()

    from src.api import db
    say("Checking database...")
    try:
        db.ensure_db(force=args.rebuild_db)
    except Exception as e:  # noqa: BLE001
        say(f"Could not build the database: {e}")
        say("Has the data pipeline run? (python -m src.data.pipeline) Is src/model present?")
        return 1

    import uvicorn
    if args.dev:
        say("Dev mode: API on http://localhost:8000  (run `npm run dev` for the UI on :3000)")
        uvicorn.run("src.api.main:app", host="127.0.0.1", port=8000, reload=False)
    else:
        build_frontend()
        say("Serving on http://localhost:3000  (Ctrl+C to stop)")
        uvicorn.run("src.api.main:app", host="127.0.0.1", port=3000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
