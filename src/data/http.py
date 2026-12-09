"""Polite HTTP fetching with on-disk caching, retries/backoff and timeouts."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

from . import config


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _cache_key(url: str, params: dict | None) -> str:
    items = json.dumps(sorted((params or {}).items()), default=str)
    return hashlib.sha1((url + "?" + items).encode("utf-8")).hexdigest()[:20]


class Fetcher:
    """HTTP client that caches every response under ``data/raw/<namespace>/``.

    ``refresh=True`` ignores existing cache files and re-downloads.
    """

    def __init__(self, refresh: bool = False, raw_dir: Path | None = None, sleep=time.sleep):
        self.refresh = refresh
        self.raw_dir = Path(raw_dir) if raw_dir else config.RAW_DIR
        self.sleep = sleep
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": config.USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"}
        )
        adapter = HTTPAdapter(pool_connections=config.MAX_WORKERS, pool_maxsize=config.MAX_WORKERS)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    # -- low level -------------------------------------------------------
    def request(self, url: str, params: dict | None = None) -> requests.Response:
        """GET with retries and exponential backoff on 429/5xx/network errors."""
        last_exc: Exception | None = None
        for attempt in range(config.MAX_RETRIES):
            try:
                self.sleep(config.MIN_REQUEST_INTERVAL)
                resp = self.session.get(url, params=params, timeout=config.REQUEST_TIMEOUT)
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
                return resp
            except requests.RequestException as exc:  # timeouts, connection errors, bad status
                last_exc = exc
                if attempt < config.MAX_RETRIES - 1:
                    self.sleep(config.BACKOFF_BASE ** (attempt + 1))
        raise RuntimeError(f"GET {url} failed after {config.MAX_RETRIES} attempts: {last_exc}")

    def _cache_path(self, namespace: str, key: str) -> Path:
        d = self.raw_dir / namespace
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key}.json"

    # -- public ----------------------------------------------------------
    def get_json(self, url: str, params: dict | None = None, namespace: str = "http") -> dict:
        """Return ``{"fetched_at", "url", "params", "payload"}`` (cached unless refresh)."""
        path = self._cache_path(namespace, _cache_key(url, params))
        if path.exists() and not self.refresh:
            return json.loads(path.read_text(encoding="utf-8"))
        resp = self.request(url, params)
        resp.raise_for_status()
        wrapper = {"fetched_at": utcnow_iso(), "url": resp.url, "params": params, "payload": resp.json()}
        path.write_text(json.dumps(wrapper), encoding="utf-8")
        return wrapper

    def get_cached_custom(self, namespace: str, key: str, producer) -> dict:
        """Cache the output of ``producer(self) -> payload`` under a named key.

        Used for large HTML pages where only a small extract is worth keeping.
        ``producer`` may raise; nothing is cached on failure.
        """
        path = self._cache_path(namespace, key)
        if path.exists() and not self.refresh:
            return json.loads(path.read_text(encoding="utf-8"))
        payload = producer(self)
        wrapper = {"fetched_at": utcnow_iso(), "payload": payload}
        path.write_text(json.dumps(wrapper), encoding="utf-8")
        return wrapper

    def download_file(self, url: str, dest: Path) -> dict:
        """Download a binary file to ``dest`` unless it exists (and not refresh)."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        meta_path = dest.with_suffix(dest.suffix + ".meta.json")
        if dest.exists() and not self.refresh:
            if meta_path.exists():
                return json.loads(meta_path.read_text(encoding="utf-8"))
            fetched = datetime.fromtimestamp(dest.stat().st_mtime, timezone.utc).replace(microsecond=0).isoformat()
            return {"fetched_at": fetched, "url": url, "origin": "cache"}
        resp = self.request(url)
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        meta = {"fetched_at": utcnow_iso(), "url": url, "bytes": len(resp.content), "origin": "download"}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        return meta
