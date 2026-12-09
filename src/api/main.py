"""FastAPI app implementing docs/contracts.md section 4."""
from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import db as dbmod

DIST_DIR = dbmod.ROOT / "dist"

PROVISIONAL_NOTICE = (
    "Phase 0 prototype built on public data only. Peer groups, outlier thresholds "
    "(|robust z| >= 2.0) and any ratio marked provisional are not calibrated against "
    "outcomes and must not be treated as statutory findings. Staff headcount, network "
    "length and asset-register data are not publicly available; employee cost is used "
    "as a staffing proxy."
)
BOOL_FIELDS = {"provisional"}


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k, v in d.items():  # pandas stores int columns with gaps as floats
        if k.startswith("population_") and isinstance(v, float) and v.is_integer():
            d[k] = int(v)
    for k in BOOL_FIELDS & d.keys():
        if d[k] is not None:
            d[k] = bool(d[k])
    return d


def create_app(db_path: Path | str | None = None, auto_build: bool = True,
               dist_dir: Path | str | None = None) -> FastAPI:
    db_path = Path(db_path) if db_path else dbmod.DB_PATH
    dist = Path(dist_dir) if dist_dir else DIST_DIR

    @asynccontextmanager
    async def lifespan(app):
        if auto_build:
            dbmod.ensure_db(db_path)
        yield

    app = FastAPI(title="Mubesko Municipal Benchmark Model", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://localhost:5173",
                       "http://127.0.0.1:3000", "http://127.0.0.1:5173"],
        allow_methods=["*"], allow_headers=["*"])

    @contextmanager
    def conn():
        if not db_path.exists():
            raise HTTPException(503, "Database not built. Run: python -m src.api.db --rebuild")
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    def q(c, sql, params=()):
        try:
            return [_row(r) for r in c.execute(sql, params).fetchall()]
        except sqlite3.OperationalError:
            return []  # table/column absent (e.g. empty model output)

    def meta(c) -> dict:
        return {r["key"]: r["value"] for r in q(c, "SELECT key, value FROM meta")}

    def find_entity(c, code: str) -> dict:
        rows = q(c, "SELECT * FROM entities WHERE UPPER(demarcation_code)=UPPER(?)", (code,))
        if not rows:
            raise HTTPException(404, f"Unknown municipality code: {code}")
        ent = rows[0]
        base = q(c, "SELECT * FROM municipalities WHERE UPPER(demarcation_code)=UPPER(?)", (code,))
        if base:  # entities should already carry these; fill any gaps
            for k, v in base[0].items():
                ent.setdefault(k, v)
        return ent

    def completeness(c) -> dict:
        out = {}
        for r in q(c, """SELECT demarcation_code AS code, COUNT(*) AS n,
                         SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS ok
                         FROM ratios GROUP BY demarcation_code"""):
            out[r["code"]] = round(r["ok"] / r["n"], 3) if r["n"] else None
        return out

    # ------------------------------------------------------------------ routes
    @app.get("/api/health")
    def health():
        with conn() as c:
            m = meta(c)
            n = q(c, "SELECT COUNT(*) AS n, SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS a FROM entities")
            n = n[0] if n else {"n": 0, "a": 0}
            dy = m.get("data_year")
            return {"status": "ok", "db_built_at": m.get("built_at"),
                    "data_year": int(dy) if dy else None,
                    "municipality_count": n["n"] or 0, "active_count": n["a"] or 0}

    @app.get("/api/meta")
    def get_meta():
        with conn() as c:
            m = meta(c)
            dy = m.get("data_year")
            return {"data_year": int(dy) if dy else None,
                    "years_available": json.loads(m.get("years_available") or "[]"),
                    "provenance": json.loads(m.get("provenance") or "[]"),
                    "ratio_defs": q(c, "SELECT * FROM ratio_defs"),
                    "peer_groups": q(c, "SELECT * FROM peer_groups ORDER BY peer_group_id"),
                    "provisional_notice": PROVISIONAL_NOTICE}

    @app.get("/api/municipalities")
    def list_municipalities(q_: Optional[str] = Query(None, alias="q"),
                            province: Optional[str] = None,
                            category: Optional[str] = None,
                            miif: Optional[str] = None,
                            peer_group: Optional[str] = None,
                            status: Optional[str] = "active"):
        where, p = [], []
        if q_:
            where.append("(LOWER(name) LIKE ? OR UPPER(demarcation_code) LIKE ?)")
            p += [f"%{q_.lower()}%", f"%{q_.upper()}%"]
        for col, val in (("province_code", province), ("category", category),
                         ("miif_category", miif), ("peer_group_id", peer_group)):
            if val:
                where.append(f"UPPER({col})=UPPER(?)")
                p.append(val)
        if status and status.lower() != "all":
            where.append("LOWER(status)=LOWER(?)")
            p.append(status)
        sql = "SELECT * FROM entities" + (" WHERE " + " AND ".join(where) if where else "") \
              + " ORDER BY name"
        with conn() as c:
            comp = completeness(c)
            flagc = {r["code"]: r["n"] for r in q(
                c, "SELECT demarcation_code AS code, COUNT(*) AS n FROM flags GROUP BY demarcation_code")}
            out = []
            for e in q(c, sql, p):
                code = e["demarcation_code"]
                out.append({
                    "code": code, "name": e.get("name"), "province": e.get("province_code"),
                    "category": e.get("category"), "miif_category": e.get("miif_category"),
                    "peer_group_id": e.get("peer_group_id"),
                    "peer_group_label": e.get("peer_group_label"),
                    "population_2022": e.get("population_2022"),
                    "households_2022": e.get("households_2022"),
                    "area_km2": e.get("area_km2"),
                    "density_per_km2": e.get("density_per_km2"),
                    "growth_rate": e.get("growth_rate_2011_2022"),
                    "flag_count": flagc.get(code, 0),
                    "data_completeness": comp.get(code),
                })
            return out

    @app.get("/api/municipalities/{code}")
    def municipality(code: str):
        with conn() as c:
            ent = find_entity(c, code)
            code = ent["demarcation_code"]
            pg = ent.get("peer_group_id")
            ratios = q(c, """
                SELECT r.ratio_id, d.label, d.unit, d.family, r.value, r.status,
                       s.n AS peer_n, s.p25, s.median, s.p75, s.min AS peer_min, s.max AS peer_max,
                       sc.peer_position, sc.robust_z,
                       d.norm_low, d.norm_high, d.norm_source, sc.norm_gap, d.provisional,
                       d.direction, d.formula, r.year, r.numerator, r.denominator
                FROM ratios r
                LEFT JOIN ratio_defs d ON d.ratio_id = r.ratio_id
                LEFT JOIN peer_stats s ON s.ratio_id = r.ratio_id AND s.peer_group_id = ?
                LEFT JOIN scores sc ON sc.demarcation_code = r.demarcation_code AND sc.ratio_id = r.ratio_id
                WHERE r.demarcation_code = ?
                ORDER BY d.family, r.ratio_id""", (pg, code))
            for r in ratios:
                r["peer"] = {"n": r.pop("peer_n"), "p25": r.pop("p25"), "median": r.pop("median"),
                             "p75": r.pop("p75"), "min": r.pop("peer_min"), "max": r.pop("peer_max")}
            flags = q(c, """SELECT f.*, d.label AS ratio_label FROM flags f
                            LEFT JOIN ratio_defs d ON d.ratio_id = f.ratio_id
                            WHERE f.demarcation_code=? ORDER BY (f.flag_type = 'red_flag') DESC, f.severity DESC""", (code,))
            audit = q(c, "SELECT * FROM audit_opinions WHERE demarcation_code=? ORDER BY financial_year_end DESC", (code,))
            missing = q(c, "SELECT * FROM missing_data_log WHERE demarcation_code=?", (code,))
            peers = q(c, """SELECT demarcation_code AS code, name, population_2022, area_km2
                            FROM entities WHERE peer_group_id=? AND demarcation_code<>?
                            ORDER BY name""", (pg, code)) if pg is not None else []
            return {"entity": ent, "ratios": ratios, "flags": flags,
                    "audit_opinions": audit, "missing": missing, "peers": peers}

    @app.get("/api/peer-groups")
    def peer_groups():
        with conn() as c:
            return q(c, """SELECT peer_group_id, label, description, member_count, rule
                           FROM peer_groups ORDER BY peer_group_id""")

    @app.get("/api/peer-groups/{group_id}")
    def peer_group(group_id: str):
        with conn() as c:
            g = q(c, "SELECT * FROM peer_groups WHERE UPPER(peer_group_id)=UPPER(?)", (group_id,))
            if not g:
                raise HTTPException(404, f"Unknown peer group: {group_id}")
            gid = g[0]["peer_group_id"]
            members = q(c, "SELECT * FROM entities WHERE peer_group_id=? ORDER BY name", (gid,))
            stats = q(c, """SELECT s.ratio_id, d.label, d.unit, s.n, s.p25, s.median, s.p75, s.min, s.max
                            FROM peer_stats s LEFT JOIN ratio_defs d ON d.ratio_id=s.ratio_id
                            WHERE s.peer_group_id=? ORDER BY d.family, s.ratio_id""", (gid,))
            return {"group": g[0], "members": members, "stats": stats}

    @app.get("/api/flags")
    def flags(ratio_id: Optional[str] = None, flag_type: Optional[str] = None,
              province: Optional[str] = None, peer_group: Optional[str] = None,
              min_severity: Optional[float] = None, limit: Optional[int] = 500):
        where, p = [], []
        for col, val in (("f.ratio_id", ratio_id), ("f.flag_type", flag_type),
                         ("e.province_code", province), ("e.peer_group_id", peer_group)):
            if val:
                where.append(f"UPPER({col})=UPPER(?)")
                p.append(val)
        if min_severity is not None:
            where.append("f.severity >= ?")
            p.append(min_severity)
        sql = """SELECT f.demarcation_code AS code, e.name, e.province_code AS province,
                        e.peer_group_label, f.ratio_id, d.label AS ratio_label, f.flag_type,
                        r.value, s.median AS peer_median, f.severity, f.message, f.provisional
                 FROM flags f
                 JOIN entities e ON e.demarcation_code = f.demarcation_code
                 LEFT JOIN ratio_defs d ON d.ratio_id = f.ratio_id
                 LEFT JOIN ratios r ON r.demarcation_code = f.demarcation_code AND r.ratio_id = f.ratio_id
                 LEFT JOIN peer_stats s ON s.peer_group_id = e.peer_group_id AND s.ratio_id = f.ratio_id"""
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY (f.flag_type = 'red_flag') DESC, f.severity DESC"
        if limit and limit > 0:
            sql += f" LIMIT {int(limit)}"
        with conn() as c:
            return q(c, sql, p)

    @app.get("/api/missing-data")
    def missing_data():
        with conn() as c:
            return q(c, "SELECT * FROM missing_data_log")

    @app.get("/api/ratios/{ratio_id}/distribution")
    def distribution(ratio_id: str, peer_group: Optional[str] = None):
        with conn() as c:
            d = q(c, "SELECT ratio_id FROM ratio_defs WHERE LOWER(ratio_id)=LOWER(?)", (ratio_id,))
            if not d:
                raise HTTPException(404, f"Unknown ratio: {ratio_id}")
            sql = """SELECT r.demarcation_code AS code, e.name, r.value, e.peer_group_id
                     FROM ratios r JOIN entities e ON e.demarcation_code = r.demarcation_code
                     WHERE r.ratio_id=? AND r.value IS NOT NULL AND r.status='ok'"""
            p = [d[0]["ratio_id"]]
            if peer_group:
                sql += " AND UPPER(e.peer_group_id)=UPPER(?)"
                p.append(peer_group)
            if not q(c, "SELECT 1 FROM peer_groups WHERE UPPER(peer_group_id)=UPPER(?)", (peer_group,)) \
                    and peer_group:
                raise HTTPException(404, f"Unknown peer group: {peer_group}")
            return q(c, sql + " ORDER BY r.value", p)

    @app.get("/api/{rest:path}")
    def api_404(rest: str):
        raise HTTPException(404, f"Unknown API route: /api/{rest}")

    # ----------------------------------------------------- built frontend (SPA)
    if dist.exists():
        index = dist / "index.html"

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            if path.startswith("assets/"):
                raise HTTPException(404)  # missing static asset: don't mask it with index.html
            if index.exists():
                return FileResponse(index)
            raise HTTPException(404)

    return app


app = create_app()
