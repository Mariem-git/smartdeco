"""Contrôle des citations (RAG strict) et garde-fous de dialogue."""
from smartdeco.agent.prompt import MAX_QUESTIONS, extract_citation_ids, is_clarifying_question, render_citations, system_prompt

PRODUCTS = {"1": {"id": 1, "name": "Fauteuil rotin Djerba", "price": 420, "buy_url": "https://example.com/p1"},
            "2": {"id": 2, "name": "Tapis jute", "price": 210, "buy_url": ""}}


def test_citations_replaced_by_database_values():
    r = render_citations("Je propose [[p:1]] et [[p:2]].", {"1", "2"}, PRODUCTS)
    assert r["text"] == "Je propose [Fauteuil rotin Djerba — 420 DT](https://example.com/p1) et Tapis jute — 210 DT."
    assert [c["id"] for c in r["cited"]] == [1, 2] and r["rejected"] == 0


def test_citation_not_returned_by_search_is_removed():
    r = render_citations("Prenez [[p:1]] et [[p:2]].", {"1"}, PRODUCTS)
    assert "Tapis" not in r["text"] and r["rejected"] == 1


def test_invented_product_is_removed():
    r = render_citations("Le [[p:999]] est parfait.", {"999"}, PRODUCTS)
    assert r["text"] == "Le est parfait." and r["cited"] == []


def test_extract_ids():
    assert extract_citation_ids("a [[p:x1]] b [[p:y_2]]") == ["x1", "y_2"]


def test_clarifying_questions():
    assert is_clarifying_question("Quelle est la surface ?")
    assert is_clarifying_question("ما هي المساحة؟")
    assert not is_clarifying_question("J'ai créé votre projet.")
    assert not is_clarifying_question("Je résume : salon, 2000 DT. Je crée le projet ?")


def test_question_limit_and_visitor_mode():
    assert "LIMITE ATTEINTE" in system_prompt(is_visitor=False, state={"questions_asked": MAX_QUESTIONS}, project_id=None)
    assert "MODE VISITEUR" in system_prompt(is_visitor=True, state={}, project_id=None)


def test_without_rag_variant():
    p = system_prompt(is_visitor=False, state={}, project_id=None, rag=False)
    assert "[[p:ID]]" not in p and "de mémoire" not in p
