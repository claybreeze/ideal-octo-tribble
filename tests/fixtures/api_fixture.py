"""Tiny synthetic fixture for API tests ONLY. Never written to data/processed."""
from types import SimpleNamespace

import pandas as pd


def fake_builder(muni, fin, audit, year=None):
    ents = muni.copy()
    ents["peer_group_id"] = ["PG1", "PG1", "PG2"][: len(ents)]
    ents["peer_group_label"] = ["B3 small-town", "B3 small-town", "Metro"][: len(ents)]
    ents["peer_basis"] = "synthetic"
    peer_groups = pd.DataFrame([
        dict(peer_group_id="PG1", label="B3 small-town", description="d", category_scope="B", member_count=2, rule="r"),
        dict(peer_group_id="PG2", label="Metro", description="d", category_scope="A", member_count=1, rule="r"),
    ])
    ratios = pd.DataFrame([
        dict(demarcation_code="WC013", ratio_id="opex_pc", value=1000.0, year=2025, numerator=1.0, denominator=1.0, status="ok"),
        dict(demarcation_code="WC013", ratio_id="cash_months", value=None, year=2025, numerator=None, denominator=1.0, status="missing_input"),
        dict(demarcation_code="WC014", ratio_id="opex_pc", value=3000.0, year=2025, numerator=1.0, denominator=1.0, status="ok"),
        dict(demarcation_code="CPT", ratio_id="opex_pc", value=2000.0, year=2025, numerator=1.0, denominator=1.0, status="ok"),
    ])
    ratio_defs = pd.DataFrame([
        dict(ratio_id="opex_pc", label="Opex per capita", unit="R", formula="opex/pop", direction="context",
             norm_low=None, norm_high=None, norm_source=None, provisional=True, family="spend"),
        dict(ratio_id="cash_months", label="Cash coverage", unit="months", formula="x", direction="norm_band",
             norm_low=1.0, norm_high=3.0, norm_source="MFMA Circular 71", provisional=False, family="financial_health"),
    ])
    peer_stats = pd.DataFrame([
        dict(peer_group_id="PG1", ratio_id="opex_pc", n=2, p25=1500.0, median=2000.0, p75=2500.0, min=1000.0, max=3000.0),
    ])
    scores = pd.DataFrame([
        dict(demarcation_code="WC013", ratio_id="opex_pc", peer_position=0.0, robust_z=-1.5, norm_gap=None),
        dict(demarcation_code="WC014", ratio_id="opex_pc", peer_position=100.0, robust_z=2.5, norm_gap=None),
    ])
    flags = pd.DataFrame([
        dict(demarcation_code="WC014", ratio_id="opex_pc", flag_type="peer_outlier_high", severity=2.5,
             message="High vs peers", provisional=True),
    ])
    return SimpleNamespace(entities=ents, peer_groups=peer_groups, ratios=ratios, ratio_defs=ratio_defs,
                           peer_stats=peer_stats, scores=scores, flags=flags)


def write_inputs(processed):
    processed.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([
        dict(demarcation_code="WC013", name="Bergrivier", province_code="WC", category="B", miif_category="B3",
             parent_code="DC1", status="active", population_2011=61897, population_2022=70276,
             growth_rate_2011_2022=1.2, avg_household_size_2022=3.4, households_2022=20670.0, area_km2=4409.46,
             area_source="mm_profile", density_per_km2=15.9),
        dict(demarcation_code="WC014", name="Saldanha Bay", province_code="WC", category="B", miif_category="B3",
             parent_code="DC1", status="active", population_2011=99193, population_2022=124000,
             growth_rate_2011_2022=2.0, avg_household_size_2022=3.1, households_2022=40000.0, area_km2=2015.0,
             area_source="mm_profile", density_per_km2=61.5),
        dict(demarcation_code="CPT", name="Cape Town", province_code="WC", category="A", miif_category="A",
             parent_code="", status="active", population_2011=3740026, population_2022=4772846,
             growth_rate_2011_2022=2.2, avg_household_size_2022=3.0, households_2022=1590000.0, area_km2=2461.0,
             area_source="mm_profile", density_per_km2=1939.0),
    ]).to_csv(processed / "municipalities.csv", index=False)
    pd.DataFrame([dict(demarcation_code="WC013", financial_year_end=2025, metric="total_operating_expenditure",
                       value_rands=1.0, source_cube="x", item_codes="1", amount_type="AUDA")]
                 ).to_csv(processed / "financials.csv", index=False)
    pd.DataFrame([dict(demarcation_code="WC013", financial_year_end=2025, opinion_code="UNQ", opinion_label="Unqualified")]
                 ).to_csv(processed / "audit_opinions.csv", index=False)
    pd.DataFrame([dict(demarcation_code="WC013", name="Bergrivier", dataset="financials", field="x",
                       issue="missing", detail="d")]).to_csv(processed / "missing_data_log.csv", index=False)
