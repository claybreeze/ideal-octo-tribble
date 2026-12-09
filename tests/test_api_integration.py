"""TestClient against the REAL built database (data/benchmark.db, built by `python -m src.api.db`)."""
import json
import math
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import db as dbmod
from src.api.main import create_app
from src.model.ratio_specs import SPECS

ROOT = Path(__file__).resolve().parents[1]
RATIO_KEYS = {"ratio_id", "label", "unit", "family", "value", "status", "peer", "peer_position", "robust_z",
              "norm_low", "norm_high", "norm_source", "norm_gap", "provisional"}
LIST_KEYS = {"code", "name", "province", "category", "miif_category", "peer_group_id", "peer_group_label",
             "population_2022", "households_2022", "area_km2", "density_per_km2", "growth_rate", "flag_count",
             "data_completeness"}
FLAG_KEYS = {"code", "name", "province", "peer_group_label", "ratio_id", "ratio_label", "flag_type", "value",
             "peer_median", "severity", "message", "provisional"}
STAT_KEYS = {"n", "p25", "median", "p75", "min", "max"}


@pytest.fixture(scope="module")
def client():
    dbmod.ensure_db(dbmod.DB_PATH)           # builds data/benchmark.db if missing/stale
    assert dbmod.DB_PATH.exists()
    with TestClient(create_app(dbmod.DB_PATH, auto_build=False, dist_dir=ROOT / "nodist")) as c:
        yield c


def walk(o, path="$"):
    """Yield (path, value) for every leaf of a JSON structure."""
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, o


# ------------------------------------------------------------------------------ health / meta
def test_health(client):
    j = client.get("/api/health").json()
    assert j["status"] == "ok" and j["data_year"] == 2025
    assert j["municipality_count"] == 292 and j["active_count"] == 257
    assert j["db_built_at"]


def test_meta(client):
    j = client.get("/api/meta").json()
    assert {"data_year", "years_available", "provenance", "ratio_defs", "peer_groups", "provisional_notice"} <= set(j)
    assert j["years_available"] == [2023, 2024, 2025]
    assert len(j["provenance"]) == 14 and all("retrieved_at" in p for p in j["provenance"])
    assert len(j["peer_groups"]) == 13
    ids = {d["ratio_id"] for d in j["ratio_defs"]}
    assert {"opex_per_capita", "employee_cost_pct_opex", "rm_pct_ppe", "debtor_days", "creditor_days",
            "cash_coverage_months", "uifw_pct_opex", "density", "audit_opinion"} <= ids
    assert "provisional" in j["provisional_notice"].lower() or "prototype" in j["provisional_notice"].lower()
    for d in j["ratio_defs"]:
        assert isinstance(d["provisional"], bool)
        assert d["direction"] in {"higher_better", "lower_better", "context", "norm_band"}


# ------------------------------------------------------------------------------ municipalities list
def test_list_default_is_257_active_sorted_by_name(client):
    j = client.get("/api/municipalities").json()
    assert len(j) == 257
    assert all(set(m) == LIST_KEYS for m in j)
    assert [m["name"] for m in j] == sorted(m["name"] for m in j)
    assert len({m["code"] for m in j}) == 257
    assert all(m["peer_group_id"] for m in j)


def test_list_status_filters(client):
    assert len(client.get("/api/municipalities?status=all").json()) == 292
    dis = client.get("/api/municipalities?status=disestablished").json()
    assert len(dis) == 35 and all(m["peer_group_id"] is None for m in dis)


def test_list_filters(client):
    j = client.get("/api/municipalities?q=berg").json()
    assert "WC013" in {m["code"] for m in j} and all("berg" in m["name"].lower() or "BERG" in m["code"] for m in j)
    assert [m["code"] for m in client.get("/api/municipalities?q=wc013").json()] == ["WC013"]
    wc = client.get("/api/municipalities?province=WC").json()
    assert len(wc) == 30 and all(m["province"] == "WC" for m in wc)
    assert len(client.get("/api/municipalities?province=wc").json()) == 30       # case-insensitive
    assert len(client.get("/api/municipalities?category=A").json()) == 8
    assert len(client.get("/api/municipalities?category=C").json()) == 44
    assert len(client.get("/api/municipalities?miif=B3").json()) == 99
    assert len(client.get("/api/municipalities?miif=b4").json()) == 61
    g = client.get("/api/municipalities?peer_group=B3-3").json()
    assert len(g) == 26 and all(m["peer_group_id"] == "B3-3" for m in g)
    assert len(client.get("/api/municipalities?province=WC&miif=B3").json()) == \
        len([m for m in wc if m["miif_category"] == "B3"])
    assert client.get("/api/municipalities?q=zzzzzz").json() == []
    assert client.get("/api/municipalities?province=XX").json() == []


def test_list_values_sane(client):
    for m in client.get("/api/municipalities").json():
        assert m["population_2022"] > 0 and m["area_km2"] > 0
        assert 0 <= m["flag_count"]
        assert m["data_completeness"] is None or 0 <= m["data_completeness"] <= 1


# ------------------------------------------------------------------------------ WC013 profile
@pytest.fixture(scope="module")
def wc013(client):
    r = client.get("/api/municipalities/WC013")
    assert r.status_code == 200
    return r.json()


def test_profile_shape(wc013):
    assert set(wc013) == {"entity", "ratios", "flags", "audit_opinions", "missing", "peers"}
    e = wc013["entity"]
    assert e["name"] == "Bergrivier" and e["province_code"] == "WC" and e["miif_category"] == "B3"
    assert e["population_2022"] == 70276 and e["population_2011"] == 61897
    assert e["growth_rate_2011_2022"] == 1.2 and e["area_km2"] == pytest.approx(4409.46)
    assert e["area_source"] == "mm_profile" and e["status"] == "active"
    assert e["peer_group_id"] == "B3-3" and e["peer_group_label"] and e["peer_basis"]
    assert e["households_2022"] == pytest.approx(70276 / 3.4, rel=0.01)


def test_profile_ratios(wc013):
    rs = wc013["ratios"]
    assert len(rs) == len(SPECS) == 28 and len({r["ratio_id"] for r in rs}) == 28
    for r in rs:
        assert RATIO_KEYS <= set(r), r["ratio_id"]
        assert STAT_KEYS == set(r["peer"])
        assert r["status"] in {"ok", "missing_input", "zero_denominator"}
        if r["status"] != "ok":
            assert r["value"] is None and r["peer_position"] is None
        else:
            assert isinstance(r["value"], (int, float))
    by = {r["ratio_id"]: r for r in rs}
    assert by["population"]["value"] == 70276
    assert by["opex_per_capita"]["value"] == pytest.approx(659642353 / 70276, rel=1e-3)
    ec = by["employee_cost_pct_opex"]
    assert (ec["norm_low"], ec["norm_high"]) == (25.0, 40.0) and "Circular 71" in ec["norm_source"]
    assert by["cash_coverage_months"]["norm_low"] == 1.0 and by["cash_coverage_months"]["norm_high"] is None
    assert 0 <= by["opex_per_capita"]["peer_position"] <= 100
    assert by["opex_per_capita"]["peer"]["p25"] <= by["opex_per_capita"]["peer"]["median"] <= by["opex_per_capita"]["peer"]["p75"]
    assert by["opex_per_capita"]["peer"]["n"] >= 8


def test_profile_flags_sorted_and_labelled(wc013):
    fl = wc013["flags"]
    assert len(fl) >= 1
    sev = [f["severity"] for f in fl]
    assert sev == sorted(sev, reverse=True)
    for f in fl:
        assert f["flag_type"] in {"peer_outlier_high", "peer_outlier_low", "outside_treasury_norm", "red_flag"}
        assert f["message"] and f["ratio_label"] and isinstance(f["provisional"], int | bool)


def test_profile_audit_peers_missing(wc013):
    ao = wc013["audit_opinions"]
    assert [a["financial_year_end"] for a in ao] == list(range(2025, 2017, -1))
    peers = wc013["peers"]
    assert len(peers) == 25 and "WC013" not in {p["code"] for p in peers}
    assert all(set(p) == {"code", "name", "population_2022", "area_km2"} for p in peers)
    assert all(m["demarcation_code"] == "WC013" for m in wc013["missing"]) and len(wc013["missing"]) > 0


def test_profile_case_insensitive_and_others(client):
    assert client.get("/api/municipalities/wc013").json()["entity"]["demarcation_code"] == "WC013"
    for code in ("CPT", "ETH", "DC1", "KZN286", "EC443"):
        j = client.get(f"/api/municipalities/{code}").json()
        assert j["entity"]["demarcation_code"] == code and len(j["ratios"]) == 28 and j["peers"]


def test_profile_for_disestablished_entity_is_graceful(client):
    r = client.get("/api/municipalities/EC103")
    assert r.status_code == 200
    j = r.json()
    assert j["entity"]["peer_group_id"] is None and j["peers"] == []


# ------------------------------------------------------------------------------ peer groups
def test_peer_group_list_and_detail(client):
    pg = client.get("/api/peer-groups").json()
    assert len(pg) == 13 and sum(g["member_count"] for g in pg) == 257
    assert all(set(g) == {"peer_group_id", "label", "description", "member_count", "rule"} for g in pg)
    d = client.get("/api/peer-groups/b3-3").json()          # case-insensitive
    assert d["group"]["peer_group_id"] == "B3-3" and len(d["members"]) == d["group"]["member_count"] == 26
    assert "WC013" in {m["demarcation_code"] for m in d["members"]}
    assert d["stats"] and all(STAT_KEYS <= set(s) and {"ratio_id", "label", "unit"} <= set(s) for s in d["stats"])
    assert all(s["p25"] <= s["median"] <= s["p75"] and s["min"] <= s["p25"] and s["p75"] <= s["max"] for s in d["stats"])


def test_metro_group_has_eight(client):
    d = client.get("/api/peer-groups/A-1").json()
    assert {m["category"] for m in d["members"]} == {"A"} and len(d["members"]) == 8


# ------------------------------------------------------------------------------ flags
def test_flags_default_sorted_and_shape(client):
    j = client.get("/api/flags").json()
    assert len(j) == 500                                    # default limit
    assert all(set(f) == FLAG_KEYS for f in j)
    # Red flags (AGSA adverse/disclaimer) first, then severity descending within each block.
    keys = [(f["flag_type"] == "red_flag", f["severity"]) for f in j]
    assert keys == sorted(keys, reverse=True)
    assert j[0]["flag_type"] == "red_flag"


def test_flags_filters(client):
    j = client.get("/api/flags?limit=0").json()
    assert len(j) == 1334  # after Circular 71 remuneration fix (incl. councillors)
    r = client.get("/api/flags?flag_type=red_flag&limit=0").json()
    assert len(r) == 13 and all(f["flag_type"] == "red_flag" and f["severity"] == 3.0 for f in r)
    r = client.get("/api/flags?ratio_id=cash_coverage_months&limit=0").json()
    assert r and all(f["ratio_id"] == "cash_coverage_months" for f in r)
    assert all(f["flag_type"] == "outside_treasury_norm" or f["flag_type"].startswith("peer_") for f in r)
    r = client.get("/api/flags?province=WC&limit=0").json()
    assert r and all(f["province"] == "WC" for f in r)
    r = client.get("/api/flags?peer_group=A-1&limit=0").json()
    assert r and all("metros" in f["peer_group_label"] for f in r)
    r = client.get("/api/flags?min_severity=5&limit=0").json()
    assert r and all(f["severity"] >= 5 for f in r)
    assert len(client.get("/api/flags?limit=7").json()) == 7
    assert client.get("/api/flags?ratio_id=nonexistent").json() == []
    r = client.get("/api/flags?flag_type=outside_treasury_norm&province=wc&min_severity=1&limit=0").json()
    assert all(f["flag_type"] == "outside_treasury_norm" and f["province"] == "WC" and f["severity"] >= 1 for f in r)


def test_flags_total_matches_model(client, bench):
    assert len(client.get("/api/flags?limit=0").json()) == len(bench.flags)


# ------------------------------------------------------------------------------ missing data / distribution
def test_missing_data_route(client):
    j = client.get("/api/missing-data").json()
    assert len(j) == len(__import__("pandas").read_csv(ROOT / "data/processed/missing_data_log.csv"))
    assert all(set(r) == {"demarcation_code", "name", "dataset", "field", "issue", "detail"} for r in j)


def test_distribution(client):
    j = client.get("/api/ratios/opex_per_capita/distribution").json()
    assert 200 < len(j) <= 257 and all(set(d) == {"code", "name", "value", "peer_group_id"} for d in j)
    vals = [d["value"] for d in j]
    assert vals == sorted(vals) and all(v is not None and v > 0 for v in vals)
    g = client.get("/api/ratios/opex_per_capita/distribution?peer_group=B3-3").json()
    assert g and all(d["peer_group_id"] == "B3-3" for d in g) and len(g) <= 26
    assert client.get("/api/ratios/OPEX_PER_CAPITA/distribution").status_code == 200


def test_distribution_excludes_missing(client):
    j = client.get("/api/ratios/debtor_days/distribution").json()
    codes = {d["code"] for d in j}
    assert "DC1" not in codes                               # district with no rates revenue
    assert len(codes) < 257


# ------------------------------------------------------------------------------ 404s / errors
@pytest.mark.parametrize("url", ["/api/municipalities/XX999", "/api/municipalities/", "/api/peer-groups/NOPE",
                                 "/api/ratios/not_a_ratio/distribution",
                                 "/api/ratios/debtor_days/distribution?peer_group=NOPE", "/api/does-not-exist",
                                 "/api/health/extra"])
def test_404s(client, url):
    r = client.get(url)
    assert r.status_code == 404, url
    assert "detail" in r.json()


def test_bad_query_types_rejected_cleanly(client):
    assert client.get("/api/flags?min_severity=abc").status_code == 422
    assert client.get("/api/flags?limit=abc").status_code == 422


def test_sql_injection_attempts_are_inert(client):
    assert client.get("/api/municipalities/WC013' OR '1'='1").status_code == 404
    assert client.get("/api/municipalities", params={"q": "'; DROP TABLE entities;--"}).json() == []
    assert client.get("/api/health").json()["municipality_count"] == 292
    r = client.get("/api/flags", params={"ratio_id": "x' OR 1=1 --"})
    assert r.status_code == 200 and r.json() == []


def test_post_not_allowed(client):
    assert client.post("/api/municipalities").status_code in (404, 405)


# ------------------------------------------------------------------------------ JSON hygiene
ALL_URLS = ["/api/health", "/api/meta", "/api/municipalities?status=all", "/api/peer-groups",
            "/api/flags?limit=0", "/api/missing-data", "/api/ratios/debtor_days/distribution",
            "/api/ratios/uifw_pct_opex/distribution"]


def test_no_nan_in_any_json(client):
    urls = ALL_URLS + [f"/api/peer-groups/{g['peer_group_id']}" for g in client.get("/api/peer-groups").json()]
    codes = [m["code"] for m in client.get("/api/municipalities?status=all").json()]
    urls += [f"/api/municipalities/{c}" for c in codes]
    bad = []
    for u in urls:
        r = client.get(u)
        assert r.status_code == 200, u
        if re.search(r"\b(NaN|Infinity|-Infinity)\b", r.text):
            bad.append(u)
        for path, v in walk(r.json()):
            if isinstance(v, float) and not math.isfinite(v):
                bad.append((u, path))
    assert bad == []


def test_json_utf8_symbols_intact(client):
    defs = {d["ratio_id"]: d for d in client.get("/api/meta").json()["ratio_defs"]}
    assert defs["area_km2"]["unit"] == "km²"
    labels = {g["label"] for g in client.get("/api/peer-groups").json()}
    assert any("·" in l for l in labels)
    assert not any("�" in l or "Â" in l for l in labels)


def test_integer_fields_are_ints(client):
    j = client.get("/api/municipalities/WC013").json()
    assert isinstance(j["entity"]["population_2022"], int) and isinstance(j["entity"]["population_2011"], int)
    assert isinstance(client.get("/api/municipalities").json()[0]["population_2022"], int)


def test_cors_headers(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_db_matches_model(client, bench):
    con = sqlite3.connect(dbmod.DB_PATH)
    try:
        n_ratios = con.execute("SELECT COUNT(*) FROM ratios").fetchone()[0]
        n_flags = con.execute("SELECT COUNT(*) FROM flags").fetchone()[0]
    finally:
        con.close()
    assert n_ratios == len(bench.ratios) and n_flags == len(bench.flags)


def test_api_works_when_db_missing(tmp_path):
    with TestClient(create_app(tmp_path / "nope.db", auto_build=False, dist_dir=tmp_path / "x")) as c:
        assert c.get("/api/health").status_code == 503


# ------------------------------------------------------------------------------ known issue (documented)
def test_red_flags_visible_in_default_flag_listing(client):
    types = {f["flag_type"] for f in client.get("/api/flags").json()}
    assert "red_flag" in types
