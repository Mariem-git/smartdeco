"""Règles métier pures : budget, contrôle automatique, statuts, couleurs, indicateurs, évaluation sans RAG."""

from smartdeco.core.domain import (
    can_transition,
    check_proposal,
    citation_validity,
    color_distance,
    color_name_to_hex,
    extract_mentions,
    match_mention,
    meets_target,
    percentile,
    ratio,
    score_mentions,
    select_within_budget,
)


def c(id_, price, cat, score):
    return {"id": id_, "price": price, "category_id": cat, "score": score}


def test_select_never_exceeds_budget():
    picked = select_within_budget(
        [c("a", 1500, "sofa", 0.9), c("b", 600, "table", 0.8), c("c", 300, "lamp", 0.7), c("d", 200, "rug", 0.6)], 2000
    )
    assert sum(p["price"] for p in picked) <= 2000
    assert [p["id"] for p in picked] == ["a", "c", "d"]


def test_select_one_per_category_best_first():
    assert [p["id"] for p in select_within_budget([c("a", 100, "lamp", 0.5), c("b", 100, "lamp", 0.9)], 1000)] == ["b"]


def test_select_max_items():
    many = [c(str(i), 10, f"cat{i}", 1 - i / 100) for i in range(20)]
    assert len(select_within_budget(many, 10_000, 6)) == 6


def test_check_blocks_budget_overrun():
    r = check_proposal(1000, None, [{"name": "Canapé", "price": 900, "quantity": 1}, {"name": "Tapis", "price": 200, "quantity": 1}])
    assert not r["ok"] and r["total"] == 1100 and r["alerts"][0]["code"] == "budget"


def test_check_counts_quantities():
    r = check_proposal(1000, None, [{"name": "Chaise", "price": 300, "quantity": 4}])
    assert r["total"] == 1200 and not r["ok"]


def test_check_furniture_too_big():
    r = check_proposal(5000, 6, [{"name": "Canapé d'angle", "price": 2000, "quantity": 1, "width_cm": 400, "depth_cm": 160}])
    assert any(a["code"] == "dimension" for a in r["alerts"])


def test_check_footprint_warning():
    r = check_proposal(
        5000,
        10,
        [
            {"name": "Lit", "price": 1000, "quantity": 1, "width_cm": 200, "depth_cm": 220},
            {"name": "Armoire", "price": 800, "quantity": 1, "width_cm": 200, "depth_cm": 60},
        ],
    )
    assert r["ok"] and any(a["code"] == "footprint" for a in r["alerts"])


def test_check_valid_proposal():
    r = check_proposal(2000, 20, [{"name": "Table", "price": 300, "quantity": 2, "width_cm": 80, "depth_cm": 80}])
    assert r == {"ok": True, "total": 600, "remaining": 1400, "alerts": []}


def test_check_empty():
    assert not check_proposal(1000, None, [])["ok"]


def test_status_flow():
    assert can_transition("AI_DRAFT", "IN_REVIEW") and can_transition("IN_REVIEW", "SENT") and can_transition("SENT", "CHANGES_REQUESTED")
    assert can_transition("CHANGES_REQUESTED", "IN_REVIEW") and can_transition("SENT", "ACCEPTED")


def test_status_no_going_back():
    assert (
        not can_transition("ACCEPTED", "SENT")
        and not can_transition("REJECTED", "IN_REVIEW")
        and not can_transition("IN_REVIEW", "ACCEPTED")
    )


def test_colors():
    assert color_name_to_hex("Beige") == "#D9C7A7"
    assert color_name_to_hex("#aabbcc") == "#AABBCC"
    assert color_name_to_hex("fuchsia fluo") is None
    assert color_distance("#123456", "#123456") == 0


CATALOG = [
    {"id": 1, "name": "Fauteuil rotin Djerba", "price": 420},
    {"id": 2, "name": "Tapis jute Naturel", "price": 210},
    {"id": 3, "name": "Lampadaire arc Luna", "price": 310},
]


def test_extract_mentions():
    text = "Je vous propose :\n- Fauteuil rotin Djerba — 420 DT\n- **Tapis en jute** : 199 DT\n- Lampe design (1 250 DT)"
    assert extract_mentions(text) == [
        {"name": "Fauteuil rotin Djerba", "price": 420},
        {"name": "Tapis en jute", "price": 199},
        {"name": "Lampe design", "price": 1250},
    ]


def test_match_requires_exact_name_and_price():
    assert match_mention({"name": "fauteuil rotin djerba", "price": 420}, CATALOG)["id"] == 1
    assert match_mention({"name": "Fauteuil rotin Djerba", "price": 400}, CATALOG) is None
    assert match_mention({"name": "Canapé inventé", "price": 900}, CATALOG) is None


def test_score_mentions():
    s = score_mentions([{"name": "Fauteuil rotin Djerba", "price": 420}, {"name": "Canapé inventé", "price": 900}], CATALOG, 1000)
    assert s == {"mentioned": 2, "existing": 1, "total": 1320, "within_budget": False}


def test_indicator_math():
    assert ratio(7, 10) == 70 and ratio(1, 0) is None
    assert percentile([10, 20, 30, 40], 95) == 40
    assert meets_target(45, ("<", 60)) is True
    assert meets_target(3.5, ("<=", 3)) is False
    assert meets_target(None, (">=", 80)) is None
    assert citation_validity([{"cited": 3, "rejected": 1}, {"cited": 1, "rejected": 0}]) == {"rate": 80, "sample": 5}
