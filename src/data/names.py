"""Name normalisation / matching between Stats SA (name-only rows) and the Treasury register."""
from __future__ import annotations

import difflib
import re
import unicodedata

# Manual aliases (normalised census name -> normalised Treasury name). These only map
# spellings; no figures are involved.
ALIASES = {
    "bojanala": "bojanalaplatinum",
    "thabomofutsanyane": "thabomofutsanyana",
}


def normalise(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"\([^)]*\)", "", s)                 # (NC), (MP)
    s = re.sub(r"\b(city of|metropolitan|municipality|district|local)\b", "", s)
    s = re.sub(r"\bdm\b\s*$", "", s.strip())         # "Cape Winelands DM"
    return re.sub(r"[^a-z0-9]", "", s)


def match_names(census_names: list[str], register_names: dict[str, str]) -> tuple[dict[str, str], list[dict]]:
    """Map census names to Treasury codes.

    ``register_names`` is ``{demarcation_code: treasury_name}`` (restricted by the caller to
    metros + districts).  Returns ``(mapping name->code, diagnostics)`` where each diagnostic is
    ``{"census_name", "code", "method"}`` and unmatched names have ``code=None``.
    """
    norm_reg: dict[str, str] = {}
    for code, nm in register_names.items():
        norm_reg.setdefault(normalise(nm), code)
    mapping: dict[str, str] = {}
    diags: list[dict] = []
    used: set[str] = set()
    for cn in census_names:
        n = normalise(cn)
        code, method = None, None
        if n in norm_reg:
            code, method = norm_reg[n], "exact_normalised"
        elif ALIASES.get(n) in norm_reg:
            code, method = norm_reg[ALIASES[n]], "alias"
        else:
            close = difflib.get_close_matches(n, list(norm_reg), n=1, cutoff=0.85)
            if close:
                code, method = norm_reg[close[0]], "fuzzy"
        if code is not None and code in used:
            code, method = None, "duplicate_target"
        if code is not None:
            used.add(code)
            mapping[cn] = code
        diags.append({"census_name": cn, "code": code, "method": method or "unmatched"})
    return mapping, diags
