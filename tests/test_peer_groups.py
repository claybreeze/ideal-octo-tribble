"""Peer-group tests on the REAL processed data."""
import pandas as pd
import pytest

from src.model import build_benchmark


@pytest.fixture(scope="module")
def ent(bench):
    return bench.entities


@pytest.fixture(scope="module")
def act(ent):
    return ent[ent.status == "active"]


def test_every_active_entity_has_group_and_basis(act):
    assert len(act) == 257
    assert act.peer_group_id.notna().all() and act.peer_group_label.notna().all()
    assert act.peer_basis.fillna("").str.len().gt(20).all()


def test_disestablished_not_grouped(ent):
    dis = ent[ent.status != "active"]
    assert len(dis) == 35 and dis.peer_group_id.isna().all()
    assert dis.peer_basis.str.contains("Not an active").all()


def test_all_groups_at_least_8_members(bench, act):
    pg = bench.peer_groups
    assert (pg.member_count >= 8).all(), pg[pg.member_count < 8]
    counts = act.groupby("peer_group_id").size()
    assert (counts >= 8).all()
    # declared member_count matches actual membership
    assert counts.to_dict() == pg.set_index("peer_group_id").member_count.to_dict()
    assert pg.member_count.sum() == 257


def test_group_ids_unique_and_labelled(bench):
    pg = bench.peer_groups
    assert pg.peer_group_id.is_unique
    assert pg.label.str.len().gt(3).all() and pg.rule.str.len().gt(10).all() and pg.description.str.len().gt(10).all()


def test_deterministic_two_builds_identical(muni, fin, audit):
    a = build_benchmark(muni, fin, audit)
    b = build_benchmark(muni.sample(frac=1, random_state=7).reset_index(drop=True), fin, audit)  # shuffled input too
    ea = a.entities.sort_values("demarcation_code").reset_index(drop=True)
    eb = b.entities.sort_values("demarcation_code").reset_index(drop=True)
    pd.testing.assert_series_equal(ea.peer_group_id, eb.peer_group_id)
    pd.testing.assert_series_equal(ea.peer_group_label, eb.peer_group_label)
    pd.testing.assert_frame_equal(a.peer_groups.reset_index(drop=True), b.peer_groups.reset_index(drop=True))
    pd.testing.assert_frame_equal(a.ratios.sort_values(["demarcation_code", "ratio_id"]).reset_index(drop=True),
                                  b.ratios.sort_values(["demarcation_code", "ratio_id"]).reset_index(drop=True))
    pd.testing.assert_frame_equal(a.peer_stats.reset_index(drop=True), b.peer_stats.reset_index(drop=True))


def test_two_builds_same_order_identical(muni, fin, audit, bench):
    again = build_benchmark(muni, fin, audit)
    pd.testing.assert_frame_equal(bench.scores.reset_index(drop=True), again.scores.reset_index(drop=True))
    pd.testing.assert_frame_equal(bench.flags.reset_index(drop=True), again.flags.reset_index(drop=True))


def test_metros_all_together_and_alone(act):
    metros = act[act.category == "A"]
    assert len(metros) == 8 and metros.peer_group_id.nunique() == 1
    gid = metros.peer_group_id.iloc[0]
    assert (act[act.peer_group_id == gid].category == "A").all()
    assert act[act.peer_group_id == gid].shape[0] == 8


def test_c1_c2_separate_and_pure(act):
    c1 = act[act.miif_category == "C1"]
    c2 = act[act.miif_category == "C2"]
    assert len(c1) == 23 and len(c2) == 21
    assert set(c1.peer_group_id).isdisjoint(set(c2.peer_group_id))
    for gid, g in act[act.category == "C"].groupby("peer_group_id"):
        assert g.miif_category.nunique() == 1, gid
    assert not (set(act[act.category == "C"].peer_group_id) & set(act[act.category != "C"].peer_group_id))


def test_b_tiers_do_not_mix(act):
    b = act[act.category == "B"]
    for gid, g in b.groupby("peer_group_id"):
        assert g.miif_category.nunique() == 1, f"{gid} mixes {sorted(g.miif_category.unique())}"
    # and the group id prefix matches the tier
    assert (b.peer_group_id.str.split("-").str[0] == b.miif_category).all()


def test_groups_split_on_population_and_density(act):
    """Within a B3 split group the median-split rule must actually separate population / density."""
    b3 = act[act.miif_category == "B3"]
    med = b3.groupby("peer_group_id").population_2022.median()
    # 'smaller' groups (B3-1, B3-2) have lower median population than 'larger' (B3-3, B3-4)
    assert max(med["B3-1"], med["B3-2"]) < min(med["B3-3"], med["B3-4"])
    dens = b3.groupby("peer_group_id").density_per_km2.median()
    assert dens["B3-1"] < dens["B3-2"] and dens["B3-3"] < dens["B3-4"]


def test_labels_match_membership(bench, act):
    pg = bench.peer_groups.set_index("peer_group_id")
    assert pg.at["A-1", "label"].startswith("A metros")
    for gid in pg.index:
        if "larger" in pg.at[gid, "label"]:
            tier = gid.split("-")[0]
            allmed = act[act.miif_category == tier].population_2022.median()
            assert act[act.peer_group_id == gid].population_2022.median() > allmed, gid
        if "smaller" in pg.at[gid, "label"]:
            tier = gid.split("-")[0]
            allmed = act[act.miif_category == tier].population_2022.median()
            assert act[act.peer_group_id == gid].population_2022.median() <= allmed, gid


def test_bergrivier_group_and_basis_sensible(act):
    b = act[act.demarcation_code == "WC013"].iloc[0]
    assert b.miif_category == "B3" and b.peer_group_id.startswith("B3-")
    assert "larger" in b.peer_group_label and "lower-density" in b.peer_group_label
    assert "B3" in b.peer_basis and "small towns" in b.peer_basis and "median" in b.peer_basis
    peers = act[(act.peer_group_id == b.peer_group_id) & (act.demarcation_code != "WC013")]
    assert len(peers) >= 20
    # peers resemble Bergrivier: same MIIF tier, population within an order of magnitude, density low
    assert (peers.population_2022.between(b.population_2022 / 4, b.population_2022 * 5)).mean() > 0.7
    assert peers.density_per_km2.median() < 20
    assert "Cederberg" in set(peers.name) or "Swartland" in set(peers.name) or len(peers) > 20


def test_every_active_entity_has_a_tier_assignment_flag(act):
    assert set(act.peer_assignment) <= {"full", "miif_only"}
    assert (act.peer_assignment == "full").all()   # no entity lacks pop/area/growth on real data


def test_small_input_falls_back_to_merge_not_crash(muni):
    """Truncated data (many small groups) must still yield groups of >= 8 or fail soft."""
    sub = muni[muni.status == "active"].groupby("miif_category", group_keys=False).head(9)
    from src.model.peers import build_peer_groups
    ent, pg = build_peer_groups(sub)
    assert ent[ent.status == "active"].peer_group_id.notna().all()
    assert (pg.member_count >= 8).all()
