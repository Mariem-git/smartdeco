import numpy as np

from smartdeco.ai.evaluation import evaluate
from smartdeco.ai.evaluation import average_precision, mean_average_precision, precision_at_k


def test_precision_at_k():
    ranked = ["a", "b", "c", "d", "e"]
    assert precision_at_k(ranked, {"a", "c", "z"}, 5) == 0.4
    assert precision_at_k(ranked, {"a"}, 1) == 1.0
    assert precision_at_k(ranked, set(), 3) == 0.0


def test_average_precision():
    # pertinents aux rangs 1 et 3 : (1/1 + 2/3) / 2
    assert abs(average_precision(["a", "x", "b"], {"a", "b"}) - (1 + 2 / 3) / 2) < 1e-9
    assert average_precision(["x", "y"], {"a"}) == 0.0
    assert mean_average_precision([(["a"], {"a"}), (["x", "a"], {"a"})]) == 0.75


def test_evaluate_perfect_ranking():
    ids = ["p1", "p2", "p3", "p4"]
    items = np.array([[1, 0], [0.9, 0.1], [0, 1], [0.1, 0.9]], dtype=np.float32)
    labels = {"p1": {"scandinave"}, "p2": {"scandinave"}, "p3": {"bohème"}, "p4": {"bohème"}}
    q = {"scandinave": np.array([1, 0], dtype=np.float32), "bohème": np.array([0, 1], dtype=np.float32)}
    r = evaluate("test", q, items, ids, labels)
    assert r["map"] == 1.0 and r["queries"] == 2
