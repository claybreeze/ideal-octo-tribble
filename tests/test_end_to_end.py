"""End-to-end: launch `python run.py` (API + built UI on :3000), probe it over real HTTP, then stop it.

Skipped if port 3000 is already in use or dist/ is missing. The server process tree is always killed.
"""
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:3000"


def _port_open(port=3000):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _get(path, raw=False):
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as r:
            body = r.read()
            return r.status, r.headers, body
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


@pytest.fixture(scope="module")
def server():
    if not (ROOT / "dist" / "index.html").exists():
        pytest.skip("dist/ not built")
    if _port_open():
        pytest.skip("port 3000 already in use")
    proc = subprocess.Popen([sys.executable, "run.py"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError("run.py exited early: " + proc.stdout.read().decode(errors="replace"))
            if _port_open():
                try:
                    if _get("/api/health")[0] == 200:
                        break
                except OSError:
                    pass
            time.sleep(0.5)
        else:
            raise RuntimeError("server did not start in 30 s")
        yield proc
    finally:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            proc.kill()
        proc.wait(timeout=15)
        for _ in range(20):
            if not _port_open():
                break
            time.sleep(0.25)


def test_health(server):
    st, _, b = _get("/api/health")
    j = json.loads(b)
    assert st == 200 and j["status"] == "ok" and j["active_count"] == 257


def test_root_serves_html_and_bundle(server):
    st, h, b = _get("/")
    html = b.decode()
    assert st == 200 and "text/html" in h["content-type"] and '<div id="root">' in html
    js = re.search(r'src="(/assets/[^"]+\.js)"', html).group(1)
    css = re.search(r'href="(/assets/[^"]+\.css)"', html).group(1)
    st, h, b = _get(js)
    assert st == 200 and "javascript" in h["content-type"] and len(b) > 50_000
    st, h, b = _get(css)
    assert st == 200 and "text/css" in h["content-type"] and len(b) > 1000


def test_spa_paths_fall_back_to_index(server):
    for p in ("/municipality/WC013", "/peer-groups/B3-3", "/flags"):
        st, h, b = _get(p)
        assert st == 200 and b'<div id="root">' in b, p


def test_api_municipality_over_http(server):
    st, _, b = _get("/api/municipalities/WC013")
    j = json.loads(b)
    assert st == 200 and j["entity"]["name"] == "Bergrivier" and j["entity"]["population_2022"] == 70276


def test_api_404_is_json_not_html(server):
    st, h, b = _get("/api/municipalities/NOPE")
    assert st == 404 and "application/json" in h["content-type"] and "detail" in json.loads(b)


def test_static_path_traversal_blocked(server):
    for p in ("/../run.py", "/%2e%2e/run.py", "/..%2f..%2frun.py", "/assets/../../run.py"):
        st, _, b = _get(p)
        assert b"uvicorn" not in b and b"def main" not in b, p

