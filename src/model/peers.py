"""Peer-group ("family group") construction.

Algorithm (deterministic, no randomness, no clustering library):
  1. Start from the MIIF category (A, B1-B4, C1, C2). Metros (A) are one group; districts are C1 vs C2.
  2. Within each B tier, split recursively at the MEDIAN of, in order: log population, log density
     (area/density), then population growth 2011-22. A split is made only if both halves would still
     hold at least SPLIT_MIN members. Max 3 levels -> max 8 groups per tier.
  3. Any group below MIN_GROUP (8) is merged into its nearest neighbour (same tier first, then
     adjacent tier; nearest by median log population).
  4. Entities missing a split variable follow the larger half at that split (so they end up
     "by MIIF tier only"); peer_basis says so.
Only status == 'active' entities are grouped.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

MIN_GROUP = 8
SPLIT_MIN = 15
TIER_ORDER = ["A", "B1", "B2", "B3", "B4"]
TIER_NAME = {"A": "metros", "B1": "secondary cities", "B2": "large towns", "B3": "small towns",
             "B4": "rural", "C1": "districts (not water authorities)", "C2": "districts (water authorities)"}
DIMS = [  # (column, short name, low word, high word)
    ("log_pop", "population", "smaller", "larger"),
    ("log_density", "density", "lower-density", "higher-density"),
    ("growth", "growth", "slower-growing", "faster-growing"),
]


def _num(df, col):
    if col not in df.columns:
        return pd.Series(np.nan, index=df.index)
    return pd.to_numeric(df[col], errors="coerce")


def _fmt_n(x):
    return f"{x:,.0f}" if x >= 100 else f"{x:,.1f}"


def prepare(muni: pd.DataFrame) -> pd.DataFrame:
    d = muni.copy()
    d["demarcation_code"] = d["demarcation_code"].astype(str).str.strip()
    status = d["status"].astype(str).str.lower() if "status" in d.columns else pd.Series("active", index=d.index)
    d["_active"] = status.eq("active")
    pop = _num(d, "population_2022")
    area = _num(d, "area_km2")
    dens = _num(d, "density_per_km2")
    dens = dens.where(dens > 0, pop / area.where(area > 0))
    d["_pop"] = pop.where(pop > 0)
    d["_area"] = area.where(area > 0)
    d["_dens"] = dens.where(dens > 0)
    d["log_pop"] = np.log(d["_pop"])
    d["log_density"] = np.log(d["_dens"])
    d["growth"] = _num(d, "growth_rate_2011_2022")
    miif = d["miif_category"].astype(str).str.strip().str.upper() if "miif_category" in d.columns else ""
    d["_miif"] = miif.where(miif.isin(TIER_ORDER + ["C1", "C2"]), "")
    cat = d["category"].astype(str).str.strip().str.upper() if "category" in d.columns else ""
    d["_cat"] = cat
    return d


def _split(idx, d, dim_i, path, out):
    """Recursively split index list `idx` (all one tier) at medians."""
    if dim_i >= len(DIMS):
        out.append((idx, path)); return
    col, name, lo, hi = DIMS[dim_i]
    vals = d.loc[idx, col]
    known = vals.dropna()
    if len(known) >= 2 * SPLIT_MIN:
        med = float(known.median())
        # Deterministic tie rule: value <= median goes low.
        low = known.index[known <= med]
        high = known.index[known > med]
        if len(low) >= SPLIT_MIN and len(high) >= SPLIT_MIN:
            missing = [i for i in idx if i not in known.index]
            big_is_low = len(low) >= len(high)
            low_idx = list(low) + (missing if big_is_low else [])
            high_idx = list(high) + ([] if big_is_low else missing)
            _split(low_idx, d, dim_i + 1, path + [(name, lo, med)], out)
            _split(high_idx, d, dim_i + 1, path + [(name, hi, med)], out)
            return
    _split(idx, d, dim_i + 1, path, out)  # no split on this dimension


def build_peer_groups(muni: pd.DataFrame):
    """Return (entities_df, peer_groups_df). entities_df has the original columns plus peer_* columns."""
    d = prepare(muni)
    act = d[d["_active"]]
    # --- tier assignment (blank MIIF -> infer, documented) ---
    tier, tier_note = {}, {}
    tier_med = {}
    for t in TIER_ORDER[1:]:
        m = act.loc[act["_miif"] == t, "log_pop"].dropna()
        if len(m):
            tier_med[t] = float(m.median())
    for i, r in act.iterrows():
        if r["_miif"]:
            tier[i] = r["_miif"]
        elif r["_cat"] == "A":
            tier[i] = "A"; tier_note[i] = "MIIF category blank; category A used"
        elif r["_cat"] == "B":
            if not math.isnan(r["log_pop"]) and tier_med:
                tier[i] = min(tier_med, key=lambda t: abs(tier_med[t] - r["log_pop"]))
                tier_note[i] = "MIIF category blank; B tier inferred from population"
            else:
                tier[i] = max(tier_med, key=lambda t: sum(1 for x in tier.values() if x == t)) if tier_med else "B3"
                tier_note[i] = "MIIF category blank and population missing; B tier assumed"
        elif r["_cat"] == "C":
            c_med = {t: float(act.loc[act["_miif"] == t, "log_pop"].median()) for t in ("C1", "C2")
                     if act.loc[act["_miif"] == t, "log_pop"].notna().any()}
            if not math.isnan(r["log_pop"]) and c_med:
                tier[i] = min(c_med, key=lambda t: abs(c_med[t] - r["log_pop"]))
            else:
                tier[i] = "C1"
            tier_note[i] = "MIIF category blank; district tier inferred"
    groups = []  # dict(tier_set, idx, path)
    for t in TIER_ORDER + ["C1", "C2"]:
        idx = [i for i, tt in tier.items() if tt == t]
        if not idx:
            continue
        out = []
        if t.startswith("B"):
            _split(sorted(idx), d, 0, [], out)
        else:
            out.append((sorted(idx), []))
        for sub, path in out:
            groups.append({"tiers": [t], "idx": sub, "path": path})

    # --- merge small groups ---
    def fam(g): return "C" if g["tiers"][0].startswith("C") else "AB"
    def medlp(g):
        v = d.loc[g["idx"], "log_pop"].dropna()
        return float(v.median()) if len(v) else 0.0
    def trank(g):
        t = g["tiers"][0]
        return TIER_ORDER.index(t) if t in TIER_ORDER else 10 + ["C1", "C2"].index(t)
    merged_notes = {}
    while True:
        small = [g for g in groups if len(g["idx"]) < MIN_GROUP]
        if not small:
            break
        g = min(small, key=lambda x: (len(x["idx"]), trank(x), medlp(x)))
        cands = [h for h in groups if h is not g and fam(h) == fam(g)]
        if not cands:
            cands = [h for h in groups if h is not g]
        if not cands:
            break
        h = min(cands, key=lambda h: (min(abs(trank(h) - trank(g)), 99), abs(medlp(h) - medlp(g)), trank(h)))
        h["idx"] = sorted(h["idx"] + g["idx"])
        for t in g["tiers"]:
            if t not in h["tiers"]:
                h["tiers"].append(t)
        h["merged"] = True
        h["path"] = h["path"] if h["tiers"] == [h["tiers"][0]] and len(h["tiers"]) == 1 else h["path"]
        groups.remove(g)

    # --- order, id, label ---
    groups.sort(key=lambda g: (trank(g), medlp(g)))
    counters = {}
    rows, ent_rows = [], {}
    for g in groups:
        base = "+".join(sorted(g["tiers"], key=lambda t: (TIER_ORDER + ["C1", "C2"]).index(t)))
        counters[base] = counters.get(base, 0) + 1
        gid = f"{base}-{counters[base]}"
        sub = d.loc[g["idx"]]
        words = [p[1] for p in g["path"]]
        merged = g.get("merged", False)
        tname = " + ".join(TIER_NAME[t] for t in sorted(g["tiers"], key=lambda t: (TIER_ORDER + ["C1", "C2"]).index(t)))
        label = f"{base} {tname}" + ("" if not words else " · " + " · ".join(words))
        if merged and len(g["tiers"]) == 1:
            label += " (merged small group)"
        # rule text
        if g["tiers"][0] == "A" and len(g["tiers"]) == 1:
            rule = "MIIF category A: all metros form one group."
        elif g["tiers"][0].startswith("C") and len(g["tiers"]) == 1:
            rule = f"MIIF category {g['tiers'][0]}: districts grouped by water-services-authority status only."
        else:
            steps = [f"{p[0]} {'<=' if p[1] in ('smaller','lower-density','slower-growing') else '>'} tier median "
                     f"({_fmt_n(math.exp(p[2])) if p[0] in ('population','density') else _fmt_n(p[2])})"
                     for p in g["path"]]
            rule = f"MIIF {' + '.join(g['tiers'])}" + (" -> " + " -> ".join(steps) if steps else " (no split: too few members)")
            if len(g["tiers"]) > 1 or merged:
                rule += f"; merged to reach the {MIN_GROUP}-member minimum."
        def rng(col, lab, unit=""):
            v = sub[col].dropna()
            if not len(v): return ""
            return f"{lab} {_fmt_n(v.min())}-{_fmt_n(v.max())}{unit} (median {_fmt_n(v.median())})"
        pieces = [rng("_pop", "population"), rng("_dens", "density", "/km²")]
        desc = (f"{len(g['idx'])} municipalities in MIIF {'/'.join(g['tiers'])} ({tname}); "
                + "; ".join(p for p in pieces if p) + ".")
        rows.append(dict(peer_group_id=gid, label=label, description=desc,
                         category_scope="/".join(g["tiers"]), member_count=len(g["idx"]), rule=rule))
        for i in g["idx"]:
            r = d.loc[i]
            miss_dims = [n for c, n, *_ in DIMS if math.isnan(r[c])]
            note = tier_note.get(i)
            if tier[i].startswith("B") and miss_dims:
                basis = (f"Assigned by MIIF category {tier[i]} only: {', '.join(miss_dims)} not available, "
                         f"so placed in the largest sub-group of the tier ({label}).")
                assign = "miif_only"
            elif tier[i] in ("A", "C1", "C2"):
                basis = f"MIIF category {tier[i]} ({TIER_NAME[tier[i]]}): " + (
                    "all metros are compared with each other." if tier[i] == "A" else
                    "districts are compared by water-services-authority status.")
                assign = "full"
            else:
                steps = ", ".join(f"{p[0]} {p[1].replace('-', ' ')} than the {tier[i]} median" if p[0] != "growth"
                                  else f"growth {p[1].replace('-', ' ')} than the {tier[i]} median"
                                  for p in g["path"])
                basis = (f"MIIF category {tier[i]} ({TIER_NAME[tier[i]]}); " +
                         (f"compared with {tname} that are {steps}." if steps else
                          "too few municipalities in the tier to split further."))
                assign = "full"
            if len(g["tiers"]) > 1:
                basis += f" Group merged across tiers ({'+'.join(g['tiers'])}) to reach {MIN_GROUP} members."
            if note:
                basis += f" Note: {note}."
            ent_rows[i] = (gid, label, basis, assign, tier[i])

    pg = pd.DataFrame(rows, columns=["peer_group_id", "label", "description", "category_scope",
                                     "member_count", "rule"])
    ent = muni.copy()
    ent["peer_group_id"] = None
    ent["peer_group_label"] = None
    ent["peer_basis"] = None
    ent["peer_assignment"] = None
    ent["peer_tier"] = None
    for i, (gid, label, basis, assign, tr) in ent_rows.items():
        ent.at[i, "peer_group_id"] = gid
        ent.at[i, "peer_group_label"] = label
        ent.at[i, "peer_basis"] = basis
        ent.at[i, "peer_assignment"] = assign
        ent.at[i, "peer_tier"] = tr
    for i in ent.index[ent["peer_group_id"].isna()]:
        if not d.at[i, "_active"]:
            ent.at[i, "peer_basis"] = "Not an active municipality (status not 'active'): excluded from peer groups and statistics."
            ent.at[i, "peer_assignment"] = "excluded"
        else:
            ent.at[i, "peer_basis"] = "No MIIF or category information: cannot be assigned a peer group."
            ent.at[i, "peer_assignment"] = "unassigned"
    return ent, pg
