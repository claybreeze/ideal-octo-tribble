import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

from api_fixture import fake_builder, write_inputs  # noqa: E402
from src.api import db  # noqa: E402
from src.api.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("apidb")
    processed = tmp / "processed"
    write_inputs(processed)
    prov = tmp / "provenance.json"
    prov.write_text(json.dumps([{"dataset": "x", "source_name": "s"}]))
    dbp = tmp / "benchmark.db"
    db.build_db(dbp, processed, prov, builder=fake_builder)
    with TestClient(create_app(dbp, auto_build=False, dist_dir=tmp / "nodist")) as c:
        yield c


def test_health(client):
    j = client.get("/api/health").json()
    assert j["status"] == "ok" and j["municipality_count"] == 3 and j["active_count"] == 3
    assert j["data_year"] == 2025


def test_meta(client):
    j = client.get("/api/meta").json()
    assert j["provenance"][0]["dataset"] == "x"
    assert len(j["ratio_defs"]) == 2 and j["provisional_notice"]


def test_list_and_filters(client):
    assert len(client.get("/api/municipalities").json()) == 3
    r = client.get("/api/municipalities?q=berg").json()
    assert [m["code"] for m in r] == ["WC013"]
    assert r[0]["growth_rate"] == 1.2 and r[0]["data_completeness"] == 0.5
    assert client.get("/api/municipalities?miif=a").json()[0]["code"] == "CPT"
    assert client.get("/api/municipalities?peer_group=pg1&province=wc").json().__len__() == 2
    assert client.get("/api/municipalities?status=disestablished").json() == []


def test_municipality_detail_case_insensitive(client):
    j = client.get("/api/municipalities/wc013").json()
    assert j["entity"]["name"] == "Bergrivier" and j["entity"]["peer_group_id"] == "PG1"
    by = {r["ratio_id"]: r for r in j["ratios"]}
    assert by["opex_pc"]["peer"]["median"] == 2000.0 and by["opex_pc"]["provisional"] is True
    assert by["cash_months"]["value"] is None and by["cash_months"]["status"] == "missing_input"
    assert by["cash_months"]["norm_high"] == 3.0
    assert [p["code"] for p in j["peers"]] == ["WC014"]
    assert j["audit_opinions"][0]["opinion_code"] == "UNQ" and len(j["missing"]) == 1


def test_404s(client):
    for url in ["/api/municipalities/XX999", "/api/peer-groups/nope",
                "/api/ratios/nope/distribution", "/api/nonsense"]:
        r = client.get(url)
        assert r.status_code == 404 and "detail" in r.json()


def test_peer_groups(client):
    assert len(client.get("/api/peer-groups").json()) == 2
    j = client.get("/api/peer-groups/pg1").json()
    assert j["group"]["peer_group_id"] == "PG1" and len(j["members"]) == 2
    assert j["stats"][0]["label"] == "Opex per capita"


def test_flags(client):
    j = client.get("/api/flags").json()
    assert j[0]["code"] == "WC014" and j[0]["peer_median"] == 2000.0 and j[0]["value"] == 3000.0
    assert j[0]["ratio_label"] == "Opex per capita" and j[0]["provisional"] is True
    assert client.get("/api/flags?min_severity=5").json() == []
    assert len(client.get("/api/flags?flag_type=peer_outlier_high&limit=1").json()) == 1


def test_missing_and_distribution(client):
    assert client.get("/api/missing-data").json()[0]["demarcation_code"] == "WC013"
    d = client.get("/api/ratios/opex_pc/distribution").json()
    assert [x["value"] for x in d] == [1000.0, 2000.0, 3000.0]
    assert len(client.get("/api/ratios/opex_pc/distribution?peer_group=PG1").json()) == 2


def test_cors(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_staleness(tmp_path):
    processed = tmp_path / "p"
    write_inputs(processed)
    dbp = tmp_path / "b.db"
    prov = tmp_path / "prov.json"
    assert db.is_stale(dbp, processed, prov)
    db.build_db(dbp, processed, prov, builder=fake_builder)
    assert not db.is_stale(dbp, processed, prov)
