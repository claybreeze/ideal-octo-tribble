"""Stats SA Census 2022 Municipal Fact Sheet (Report 03-01-82) PDF parser.

PyMuPDF yields one value per text line.  Every table row is ``<name line>`` followed by a
fixed number of numeric lines.  Numbers use space (or NBSP) thousands separators and
comma decimals (``61 897`` / ``2,9``).  Local municipalities are labelled
``WC013  : Bergrivier``; metros, districts, provinces and South Africa appear by name only.

Pure functions (``parse_number``, ``parse_page_records`` ...) take plain strings so they can
be unit-tested without the PDF.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import pandas as pd

NUM_RE = re.compile(r"^[-−–]?\d[\d\s  ]*(?:,\d+)?$")
CODE_NAME_RE = re.compile(r"^([A-Z]{2,3}\d{2,3})\s*:\s*(.+)$")

PROVINCE_NAMES = {
    "eastern cape", "free state", "gauteng", "kwazulu-natal", "limpopo", "mpumalanga",
    "north west", "northern cape", "western cape",
}

# (table kind, expected numeric values per row, column names in order)
TABLE_LAYOUTS = {
    "demographics": (14, [
        "population_2011", "population_2022", "pct_u15_2011", "pct_u15_2022", "pct_15_64_2011", "pct_15_64_2022",
        "pct_65plus_2011", "pct_65plus_2022", "dependency_2011", "dependency_2022", "median_age_2011",
        "median_age_2022", "growth_2001_2011", "growth_2011_2022",
    ]),
    "households": (6, [
        "avg_hh_size_2011", "avg_hh_size_2022", "pct_female_headed_2011", "pct_female_headed_2022",
        "pct_formal_dwelling_2011", "pct_formal_dwelling_2022",
    ]),
    "services": (8, [
        "pct_flush_toilet_2011", "pct_flush_toilet_2022", "pct_refuse_weekly_2011", "pct_refuse_weekly_2022",
        "pct_piped_water_2011", "pct_piped_water_2022", "pct_electricity_2011", "pct_electricity_2022",
    ]),
}


def parse_number(text: str) -> float | None:
    """Parse a Stats SA number: ``61 897`` -> 61897.0, ``2,9`` -> 2.9, ``-0,2`` -> -0.2."""
    t = text.strip()
    if not NUM_RE.match(t):
        return None
    t = t.replace("−", "-").replace("–", "-")
    t = re.sub(r"[\s  ]", "", t).replace(",", ".")
    return float(t)


def classify_page(text: str) -> str | None:
    """Return the table kind of a page, or None if it holds no municipal table."""
    if "Exponential" in text and "DEMOGRAPHICS" in text:
        return "demographics"
    if "Average Household Size" in text and "HOUSEHOLDS" in text:
        return "households"
    if "Flush Toilet" in text and "Weekly Refuse" in text:
        return "services"
    return None


def parse_page_records(text: str, n_values: int) -> list[tuple[str, list[float]]]:
    """Split a page into ``(row label, numeric values)`` records with exactly ``n_values`` numbers.

    Header lines (``2011``, ``2022``, ``<15`` ...) form pseudo-records that never have the right
    count of numeric values *and* a label that looks like an entity, so they are filtered by the
    caller via ``is_entity_label``.
    """
    records: list[tuple[str, list[float]]] = []
    label: str | None = None
    values: list[float] = []

    def flush():
        nonlocal label, values
        if label is not None and len(values) == n_values:
            records.append((label, values))
        label, values = None, []

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        num = parse_number(line)
        if num is not None and label is not None:
            values.append(num)
            continue
        # text line: a new record, unless it continues a wrapped label (previous label ends with
        # a hyphen, or this line starts lower-case and is not itself a code row)
        if (label is not None and not values and not CODE_NAME_RE.match(line)
                and (label.endswith("-") or line[:1].islower())):
            label = f"{label}{'' if label.endswith('-') else ' '}{line}"
        else:
            flush()
            label = line
    flush()
    return [(lab, vals) for lab, vals in records if is_entity_label(lab)]


def is_entity_label(label: str) -> bool:
    if CODE_NAME_RE.match(label):
        return True
    low = label.lower()
    if low in PROVINCE_NAMES or low == "south africa":
        return True
    # name-only rows (metros / districts): short plain names, not table headings
    bad = ("census 2022", "fact sheet", "demographics", "households", "municipality", "exponential", "age structure",
           "median age", "dependency", "average household", "female headed", "formal dwellings", "flush toilet",
           "weekly refuse", "piped water", "electricity for", "growth", "population", "total", "south africa,")
    return not any(b in low for b in bad) and len(label) < 60 and bool(re.match(r"^[A-Za-z]", label))


def split_label(label: str) -> tuple[str | None, str]:
    """``'WC013  : Bergrivier'`` -> (``'WC013'``, ``'Bergrivier'``); name-only -> (None, name)."""
    m = CODE_NAME_RE.match(label)
    if m:
        return m.group(1), m.group(2).strip()
    return None, label.strip()


def parse_factsheet(page_texts: Iterable[str]) -> tuple[pd.DataFrame, dict]:
    """Parse all pages into one wide DataFrame keyed by ``key`` (code or lower-case name).

    Returns ``(df, diagnostics)``.  ``df`` has columns ``key, code, name, <all value columns>``.
    Rows of the same entity from several tables are merged.  Provinces and "South Africa" are
    kept (``level='province'/'national'``) so they can be excluded or used for validation.
    """
    merged: dict[str, dict] = {}
    diag = {"pages": {}, "duplicate_labels": []}
    for idx, text in enumerate(page_texts):
        kind = classify_page(text)
        if kind is None:
            continue
        n, cols = TABLE_LAYOUTS[kind]
        recs = parse_page_records(text, n)
        diag["pages"][idx] = {"kind": kind, "rows": len(recs)}
        for label, vals in recs:
            code, name = split_label(label)
            key = code if code else name.lower()
            row = merged.setdefault(key, {"key": key, "code": code, "name": name})
            for c, v in zip(cols, vals):
                if c in row and row[c] is not None and row[c] != v:
                    diag["duplicate_labels"].append((key, c, row[c], v))
                    continue
                row[c] = v
    df = pd.DataFrame(list(merged.values()))
    if df.empty:
        return df, diag

    def level(r):
        if isinstance(r["code"], str) and r["code"]:
            return "local"
        low = r["name"].lower()
        if low == "south africa":
            return "national"
        if low in PROVINCE_NAMES:
            return "province"
        return "metro_or_district"

    df["level"] = df.apply(level, axis=1)
    return df, diag


def extract_page_texts(pdf_path: Path) -> list[str]:
    import fitz  # PyMuPDF

    with fitz.open(str(pdf_path)) as doc:
        return [page.get_text() for page in doc]
