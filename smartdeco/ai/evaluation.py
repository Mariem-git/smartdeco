"""Métriques de recherche d'information pour l'axe de recherche 2 (précision top-k, mAP) et classement."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def precision_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """Part des k premiers résultats qui sont pertinents."""
    if k <= 0:
        return 0.0
    return sum(1 for r in ranked[:k] if r in relevant) / k


def average_precision(ranked: Sequence[str], relevant: set[str]) -> float:
    """Moyenne des précisions à chaque rang où un élément pertinent est retrouvé."""
    if not relevant:
        return 0.0
    hits, total = 0, 0.0
    for i, r in enumerate(ranked, start=1):
        if r in relevant:
            hits += 1
            total += hits / i
    return total / len(relevant)


def mean_average_precision(runs: Sequence[tuple[Sequence[str], set[str]]]) -> float:
    return sum(average_precision(r, rel) for r, rel in runs) / len(runs) if runs else 0.0


def rank(query: np.ndarray, items: np.ndarray, ids: list[str]) -> list[str]:
    return [ids[i] for i in np.argsort(-(items @ query))]


def evaluate(name: str, query_vecs: dict[str, np.ndarray], item_vecs: np.ndarray, ids: list[str], labels: dict[str, set[str]]) -> dict:
    runs, p5, p10 = [], [], []
    for style, q in query_vecs.items():
        relevant = {pid for pid in ids if style in labels[pid]}
        if not relevant:
            continue
        ranked = rank(q, item_vecs, ids)
        runs.append((ranked, relevant))
        p5.append(precision_at_k(ranked, relevant, 5))
        p10.append(precision_at_k(ranked, relevant, 10))
    return {
        "model": name,
        "queries": len(runs),
        "precision_at_5": round(float(np.mean(p5)), 4) if p5 else 0.0,
        "precision_at_10": round(float(np.mean(p10)), 4) if p10 else 0.0,
        "map": round(mean_average_precision(runs), 4),
    }
