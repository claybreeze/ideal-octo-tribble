"""Land area (km2): Municipal Money profile pages + Wikipedia cross-check list.

Municipal Money profile pages embed a JSON blob ``"geography": {... "square_kms": ...}``.
The blob printed first on a page is the page's OWN geography, with its ancestors nested under
``"ancestors"`` (each with its own ``square_kms``), so we decode the JSON object and read
``square_kms`` from the top level only - never grep the first ``square_kms`` in the HTML.

The slug-less URL ``/profiles/<geo_level>-<CODE>/`` redirects to the canonical slug URL, so
slugs never need to be derived.  District ``square_kms`` on these pages is wrong (e.g. West
Coast DC1 = 3,130 km2 vs ~31,000 true) so districts are summed from their member locals.
"""
from __future__ import annotations

import io
import json
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from . import config
from .http import Fetcher

GEOGRAPHY_MARKER = re.compile(r'"geography"\s*:\s*\{')


# --------------------------------------------------------------------------
# Municipal Money
# --------------------------------------------------------------------------


def geo_level_for_category(category: str) -> str:
    """Profile-page geo level: districts are ``district``; metros and locals are ``municipality``."""
    return "district" if category == "C" else "municipality"


def profile_url(code: str, category: str) -> str:
    return f"{config.MM_PROFILE_BASE}/{geo_level_for_category(category)}-{code}/"


def extract_own_geography(html: str, code: str) -> dict | None:
    """Return the page's own ``geography`` object (matching ``code``), without ancestors."""
    dec = json.JSONDecoder()
    for m in GEOGRAPHY_MARKER.finditer(html):
        start = html.index("{", m.start() + len('"geography"'))
        try:
            obj, _ = dec.raw_decode(html[start:])
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if str(obj.get("geo_code", "")).upper() == code.upper():
            return _slim(obj)
    return None


def _slim(obj: dict) -> dict:
    keep = ("geo_code", "geo_level", "full_geoid", "name", "short_name", "slug", "square_kms", "category", "miif_category")
    return {k: obj.get(k) for k in keep}


def fetch_mm_geography(f: Fetcher, code: str, category: str) -> dict:
    """Fetch + cache the own-geography extract for one municipality.

    Returns ``{"fetched_at", "payload": {...}|None, "error": str|None}``.  Failures are cached
    as errors only for the run (not written) so they are retried next time.
    """
    url = profile_url(code, category)

    def producer(fetcher: Fetcher):
        resp = fetcher.request(url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} for {url}")
        geo = extract_own_geography(resp.text, code)
        if geo is None:
            raise RuntimeError(f"no geography JSON for {code} at {resp.url}")
        geo["final_url"] = resp.url
        return geo

    try:
        w = f.get_cached_custom("mm_geography", code, producer)
        return {"fetched_at": w["fetched_at"], "payload": w["payload"], "error": None}
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        return {"fetched_at": None, "payload": None, "error": str(exc)}


def fetch_mm_geographies(f: Fetcher, targets: list[tuple[str, str]]) -> dict[str, dict]:
    """``targets`` = [(code, category)].  Runs with at most ``MAX_WORKERS`` threads."""
    with ThreadPoolExecutor(max_workers=config.MAX_WORKERS) as ex:
        results = list(ex.map(lambda t: fetch_mm_geography(f, t[0], t[1]), targets))
    return {t[0]: r for t, r in zip(targets, results)}


# --------------------------------------------------------------------------
# Wikipedia
# --------------------------------------------------------------------------

CODE_RE = re.compile(r"^[A-Z]{2,4}\d{0,3}$")


def _to_float(x) -> float | None:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    s = re.sub(r"\[[^\]]*\]", "", str(x))  # strip footnote markers
    s = re.sub(r"[\s ,]", "", s)
    try:
        return float(s)
    except ValueError:
        return None


def _flat(col) -> str:
    if isinstance(col, tuple):
        parts = [str(p) for p in col if str(p) and not str(p).startswith("Unnamed")]
        return " ".join(dict.fromkeys(parts))
    return str(col)


def parse_wikipedia_tables(html: str) -> dict[str, pd.DataFrame]:
    """Return ``{"current": df, "dissolved": df}`` from the Wikipedia article HTML.

    ``current`` columns: code, wiki_name, wiki_area_km2, wiki_population_2022, wiki_group
    (metro / district / local).  ``dissolved``: code, wiki_name, dissolved, fate.
    """
    tables = pd.read_html(io.StringIO(html))
    current_parts: list[pd.DataFrame] = []
    dissolved = pd.DataFrame(columns=["code", "wiki_name", "dissolved", "fate"])
    for t in tables:
        cols = [_flat(c) for c in t.columns]
        t = t.copy()
        t.columns = cols
        low = [c.lower() for c in cols]
        if "code" not in low:
            continue
        code_col = cols[low.index("code")]
        name_col = cols[low.index("name")] if "name" in low else cols[0]
        if "dissolved" in low:
            d = pd.DataFrame({
                "code": t[code_col].astype(str).str.strip(),
                "wiki_name": t[name_col].astype(str),
                "dissolved": t[cols[low.index("dissolved")]].astype(str),
                "fate": t[cols[low.index("fate")]].astype(str) if "fate" in low else "",
            })
            dissolved = pd.concat([dissolved, d[d.code.map(lambda c: bool(CODE_RE.match(c)))]], ignore_index=True)
            continue
        area_cols = [c for c in cols if c.lower().startswith("area") and "sq mi" not in c.lower()]
        pop_cols = [c for c in cols if c.lower().startswith("population")]
        if not area_cols or not pop_cols:
            continue
        area_col = next((c for c in area_cols if "km" in c.lower()), area_cols[0])
        df = pd.DataFrame({
            "code": t[code_col].astype(str).str.strip(),
            "wiki_name": t[name_col].astype(str),
            "wiki_area_km2": t[area_col].map(_to_float),
            "wiki_population_2022": t[pop_cols[0]].map(_to_float),
        })
        df = df[df.code.map(lambda c: bool(CODE_RE.match(c))) & df.wiki_area_km2.notna()]
        n_name = df.wiki_name.str.lower()
        df["wiki_group"] = n_name.map(
            lambda s: "district" if "district" in s else ("metro" if "metropolitan" in s else "local")
        )
        current_parts.append(df)
    current = pd.concat(current_parts, ignore_index=True) if current_parts else pd.DataFrame(
        columns=["code", "wiki_name", "wiki_area_km2", "wiki_population_2022", "wiki_group"])
    return {"current": current.drop_duplicates("code").reset_index(drop=True), "dissolved": dissolved}


def fetch_wikipedia(f: Fetcher) -> tuple[dict[str, pd.DataFrame], str]:
    w = f.get_json(config.WIKI_API_URL, namespace="wikipedia")
    html = w["payload"]["parse"]["text"]
    return parse_wikipedia_tables(html), w["fetched_at"]
