"""Unit tests of the pure data-layer functions (no network)."""
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.data import area, names, pipeline, statssa, treasury

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data" / "raw" / "statssa_census2022_municipal_factsheet.pdf"


# ---------------------------------------------------------------- parse_number
@pytest.mark.parametrize("text,expected", [
    ("61 897", 61897.0),
    ("70 276", 70276.0),
    ("4 772 846", 4772846.0),
    ("2,9", 2.9),
    ("1,2", 1.2),
    ("-0,2", -0.2),
    ("−0,2", -0.2),            # unicode minus
    ("61 897", 61897.0),        # NBSP thousands separator
    ("61 897", 61897.0),        # narrow NBSP
    ("  1 234,56 ", 1234.56),
    ("0", 0.0),
    ("28", 28.0),
])
def test_parse_number_ok(text, expected):
    assert statssa.parse_number(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "Bergrivier", "WC013  : Bergrivier", "<15", "n/a", "2011", "1,2,3x", "-"])
def test_parse_number_rejects(text):
    # "2011" parses as a number (a header year) - handled by record structure, not parse_number
    if text == "2011":
        assert statssa.parse_number(text) == 2011.0
    else:
        assert statssa.parse_number(text) is None


# --------------------------------------------------------- record parsing (synthetic)
SYN_PAGE = "\n".join([
    "DEMOGRAPHICS", "Exponential", "2011", "2022",
    "WC013  : Bergrivier", "61 897", "70 276", "24,9", "22,3", "68,1", "69,1", "7,0", "8,6",
    "46,9", "44,7", "29", "32", "2,9", "1,2",
    "Cape Town", "3 740 031", "4 772 846", "25,0", "23,0", "70,0", "69,0", "5,0", "6,0",
    "44,0", "45,0", "28", "30", "2,6", "2,4",
])


def test_parse_page_records_synthetic():
    recs = statssa.parse_page_records(SYN_PAGE, 14)
    labels = [r[0] for r in recs]
    assert "WC013  : Bergrivier" in labels and "Cape Town" in labels
    berg = dict(recs)["WC013  : Bergrivier"]
    assert berg[0] == 61897 and berg[1] == 70276 and berg[-1] == 1.2 and len(berg) == 14


def test_split_label_and_level():
    assert statssa.split_label("WC013  : Bergrivier") == ("WC013", "Bergrivier")
    assert statssa.split_label("Cape Town") == (None, "Cape Town")
    assert statssa.is_entity_label("Gauteng") and not statssa.is_entity_label("Census 2022 Municipal Fact Sheet")


def test_wrapped_label_joined():
    # supported wrap styles: trailing hyphen, or a lower-case continuation line.
    # (A wrapped label whose continuation starts with a capital is NOT joined - documented limitation;
    # the real PDF parses all 257 entities with every field, so it does not occur in practice.)
    page = "\n".join(["DEMOGRAPHICS", "Exponential", "Nongoma-", "Ulundi"] + ["1"] * 14)
    recs = statssa.parse_page_records(page, 14)
    assert recs and recs[0][0] == "Nongoma-Ulundi"
    page = "\n".join(["DEMOGRAPHICS", "Exponential", "Ray Nkonyeni", "and more"] + ["1"] * 14)
    assert statssa.parse_page_records(page, 14)[0][0] == "Ray Nkonyeni and more"


# ------------------------------------------------------------ real PDF (Bergrivier)
@pytest.fixture(scope="module")
def factsheet():
    if not PDF.exists():
        pytest.skip("Census fact sheet PDF not cached in data/raw")
    texts = statssa.extract_page_texts(PDF)
    df, diag = statssa.parse_factsheet(texts)
    return df, diag


def test_factsheet_bergrivier_values(factsheet):
    df, _ = factsheet
    b = df[df.code == "WC013"].iloc[0]
    assert b.population_2011 == 61897
    assert b.population_2022 == 70276
    assert b.growth_2011_2022 == 1.2
    assert b.avg_hh_size_2022 == pytest.approx(3.4)


def test_factsheet_counts(factsheet):
    df, diag = factsheet
    lv = df.level.value_counts().to_dict()
    assert lv["local"] == 205
    assert lv["metro_or_district"] == 52          # 8 metros + 44 districts
    assert lv["province"] == 9 and lv["national"] == 1
    assert diag["duplicate_labels"] == []         # no conflicting duplicate rows


def test_factsheet_all_locals_have_every_field(factsheet):
    df, _ = factsheet
    loc = df[df.level == "local"]
    needed = ["population_2011", "population_2022", "growth_2011_2022", "avg_hh_size_2022",
              "pct_flush_toilet_2022", "pct_refuse_weekly_2022", "pct_piped_water_2022", "pct_electricity_2022"]
    assert loc[needed].notna().all().all()
    assert (loc.population_2022 > 0).all()


def test_factsheet_province_totals_sane(factsheet):
    df, _ = factsheet
    sa = df[df.level == "national"].iloc[0]
    assert 60e6 < sa.population_2022 < 64e6       # Census 2022 = 62.0 m
    locs = df[df.level == "local"].population_2022.sum() + df[df.name.str.lower().isin(
        ["buffalo city", "city of cape town", "cape town", "ekurhuleni", "city of johannesburg", "johannesburg",
         "mangaung", "nelson mandela bay", "ethekwini", "city of tshwane", "tshwane"])].population_2022.sum()
    assert locs < sa.population_2022 * 1.01


# ------------------------------------------------------------- own geography extraction
def _html(own_sq, anc_sq, code="WC013"):
    own = ('{"geo_level": "municipality", "geo_code": "%s", "name": "Bergrivier", "square_kms": %s, '
           '"ancestors": [{"geo_level": "district", "geo_code": "DC1", "square_kms": %s}]}' % (code, own_sq, anc_sq))
    return ('<html><script>var x = {"profile": 1, "geography": %s, "other": {"square_kms": 999}};</script>'
            '<p>"geography": {"geo_code": "DC1", "square_kms": 3130}</p></html>') % own


def test_extract_own_geography_ignores_ancestor():
    geo = area.extract_own_geography(_html(4409.46, 3130.0), "WC013")
    assert geo["square_kms"] == 4409.46
    assert geo["geo_code"] == "WC013"
    assert "ancestors" not in geo


def test_extract_own_geography_case_insensitive_and_missing():
    assert area.extract_own_geography(_html(10.5, 20.0), "wc013")["square_kms"] == 10.5
    assert area.extract_own_geography(_html(10.5, 20.0), "ZZ999") is None
    assert area.extract_own_geography("<html>no json</html>", "WC013") is None


def test_extract_own_geography_when_ancestor_blob_comes_first():
    html = ('"geography": {"geo_code": "DC1", "square_kms": 3130, "ancestors": []} '
            '"geography": {"geo_code": "WC013", "square_kms": 4409.46}')
    assert area.extract_own_geography(html, "WC013")["square_kms"] == 4409.46


def test_profile_url_levels():
    assert area.profile_url("WC013", "B").endswith("/municipality-WC013/")
    assert area.profile_url("CPT", "A").endswith("/municipality-CPT/")
    assert area.profile_url("DC1", "C").endswith("/district-DC1/")


# --------------------------------------------------------------- district area sum
def _m(rows):
    return pd.DataFrame(rows, columns=["demarcation_code", "category", "parent_code", "status", "area_km2"])


def test_sum_district_areas_basic():
    m = _m([("DC1", "C", "", "active", np.nan),
            ("WC011", "B", "DC1", "active", 100.0), ("WC012", "B", "DC1", "active", 250.5),
            ("WC099", "B", "DC1", "disestablished", 9999.0),     # ignored
            ("DC2", "C", "", "active", np.nan), ("WC021", "B", "DC2", "active", 10.0)])
    s = pipeline.sum_district_areas(m).set_index("demarcation_code")
    assert s.at["DC1", "area_km2_sum"] == pytest.approx(350.5)
    assert s.at["DC1", "n_members"] == 2
    assert s.at["DC2", "area_km2_sum"] == 10.0


def test_sum_district_areas_missing_member_gives_nan_not_partial_sum():
    m = _m([("WC011", "B", "DC1", "active", 100.0), ("WC012", "B", "DC1", "active", np.nan)])
    s = pipeline.sum_district_areas(m).set_index("demarcation_code")
    assert math.isnan(s.at["DC1", "area_km2_sum"]) and s.at["DC1", "n_missing"] == 1


def test_district_area_equals_sum_of_locals_on_real_data(active):
    d = active[active.category == "C"].set_index("demarcation_code")
    s = pipeline.sum_district_areas(active).set_index("demarcation_code")
    assert (d.area_source == "derived_sum_of_locals").all()
    diff = (d.area_km2 - s.area_km2_sum.reindex(d.index)).abs()
    assert (diff < 0.05).all(), diff[diff >= 0.05]
    # West Coast: the MM profile value (3,130) is known-wrong; true is about 31,000
    assert 30500 < d.at["DC1", "area_km2"] < 31500


# -------------------------------------------------------------------- name matching
def test_match_names_exact_alias_fuzzy_and_unmatched():
    reg = {"DC19": "Thabo Mofutsanyana", "DC37": "Bojanala Platinum", "DC1": "West Coast",
           "CPT": "City of Cape Town", "DC2": "Cape Winelands"}
    mapping, diags = names.match_names(
        ["Thabo Mofutsanyane", "Bojanala", "West Coast", "Cape Town", "Cape Winelands DM", "Nowhere"], reg)
    assert mapping["Thabo Mofutsanyane"] == "DC19"
    assert mapping["Bojanala"] == "DC37"
    assert mapping["West Coast"] == "DC1"
    assert mapping["Cape Town"] == "CPT"
    assert mapping["Cape Winelands DM"] == "DC2"
    assert "Nowhere" not in mapping
    by = {d["census_name"]: d for d in diags}
    assert by["Bojanala"]["method"] == "alias" and by["Nowhere"]["method"] == "unmatched"


def test_match_names_no_duplicate_targets():
    mapping, diags = names.match_names(["West Coast", "West Coast DM"], {"DC1": "West Coast"})
    assert list(mapping.values()) == ["DC1"]
    assert {d["method"] for d in diags} == {"exact_normalised", "duplicate_target"}


def test_normalise():
    assert names.normalise("City of Cape Town") == names.normalise("Cape Town")
    assert names.normalise("Nelson Mandela Bay Metropolitan Municipality") == "nelsonmandelabay"


def test_census_name_matches_all_52_unique_non_fuzzy():
    df = pd.read_csv(ROOT / "data" / "processed" / "census_name_matches.csv")
    assert len(df) == 52 and df.code.notna().all() and df.code.is_unique
    assert "fuzzy" not in set(df.method)


# ------------------------------------------------------------------- treasury pure
def test_build_cut():
    assert treasury.build_cut([("financial_year_end.year", (2025,)), ("amount_type.code", ("AUDA",)),
                               ("item.code", ("4400", "3100"))]) == \
        'financial_year_end.year:2025|amount_type.code:"AUDA"|item.code:"4400";"3100"'


def _rows(items, year=2025, code="WC013", key="item.code", measure="amount.sum"):
    return [{"demarcation.code": code, "financial_year_end.year": year, key: i, measure: v} for i, v in items]


def test_rows_to_values_sums_only_spec_codes_and_does_not_double_count():
    spec = treasury.SPEC_BY_METRIC["service_charges_revenue"]
    rows = _rows([("0300", 10.0), ("0400", 5.0), ("0500", None), ("0600", 1.0), ("2900", 999.0)])
    v = treasury.rows_to_values(rows, spec)[("WC013", 2025)]
    assert v["value"] == 16.0 and v["item_codes"] == "0300+0400+0600"


def test_rows_to_values_all_null_is_none_not_zero():
    spec = treasury.SPEC_BY_METRIC["property_rates_revenue"]
    v = treasury.rows_to_values(_rows([("1800", None)]), spec)[("WC013", 2025)]
    assert v["value"] is None


def test_rows_to_values_duplicate_row_raises():
    spec = treasury.SPEC_BY_METRIC["employee_related_costs"]
    with pytest.raises(ValueError):
        treasury.rows_to_values(_rows([("3100", 1.0), ("3100", 2.0)]), spec)


def test_rows_to_values_row_filter_debtors():
    spec = treasury.SPEC_BY_METRIC["consumer_debtors_total"]
    rows = [{"demarcation.code": "A", "financial_year_end.year": 2025, "item.code": "2000",
             "customer_group.code": g, "total_amount.sum": v} for g, v in [("", 100.0), ("2200", 100.0)]]
    assert treasury.rows_to_values(rows, spec)[("A", 2025)]["value"] == 100.0


@pytest.mark.parametrize("metric,val,expected_issue", [
    ("total_operating_expenditure", 0.0, "zero_reported"),
    ("total_operating_expenditure", -5.0, "negative_reported"),
    ("total_operating_expenditure", 5.0, None),
    ("cash_and_equivalents", 0.0, None),          # a real zero cash balance is allowed
    ("cash_and_equivalents", -3.0, None),
    ("trade_creditors_total", -1.0, "negative_reported"),
])
def test_apply_plausibility(metric, val, expected_issue):
    v, issue = treasury.apply_plausibility(treasury.SPEC_BY_METRIC[metric], val)
    assert issue == expected_issue
    assert (v is None) == (expected_issue is not None)


def test_apply_plausibility_none_passthrough():
    assert treasury.apply_plausibility(treasury.SPEC_BY_METRIC["total_operating_revenue"], None) == (None, None)


def test_choose_capex():
    assert treasury.choose_capex(100.0, 120.0) == (100.0, "primary")
    assert treasury.choose_capex(0.5, 1000.0) == (1000.0, "fallback_cflow")       # primary ~0 -> fallback
    assert treasury.choose_capex(None, -1000.0) == (1000.0, "fallback_cflow")      # sign flipped
    assert treasury.choose_capex(None, None) == (None, "none")
    assert treasury.choose_capex(50.0, None) == (50.0, "primary")


# ------------------------------------------------------------- Wikipedia parsing
WIKI = """
<table><tr><th>Code</th><th>Name</th><th>Area (km2)</th><th>Population (2022)</th></tr>
<tr><td>WC013</td><td>Bergrivier Local Municipality</td><td>4,407</td><td>70,276[1]</td></tr>
<tr><td>DC1</td><td>West Coast District Municipality</td><td>31,119</td><td>466,000</td></tr>
<tr><td>CPT</td><td>City of Cape Town Metropolitan Municipality</td><td>2,461</td><td>4,772,846</td></tr></table>
<table><tr><th>Code</th><th>Name</th><th>Dissolved</th><th>Fate</th></tr>
<tr><td>EC103</td><td>Ikwezi</td><td>2016</td><td>merged</td></tr></table>
"""


def test_parse_wikipedia_tables():
    t = area.parse_wikipedia_tables(WIKI)
    cur = t["current"].set_index("code")
    assert cur.at["WC013", "wiki_area_km2"] == 4407 and cur.at["WC013", "wiki_population_2022"] == 70276
    assert cur.at["DC1", "wiki_group"] == "district" and cur.at["CPT", "wiki_group"] == "metro"
    assert t["dissolved"].code.tolist() == ["EC103"]
