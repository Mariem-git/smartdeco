"""
Règles métier pures (sans base de données), testées unitairement :
sélection sous budget, contrôle automatique, machine à états, couleurs,
calculs des indicateurs (5.7, 11.2) et extraction pour l'évaluation RAG (12.2).
"""

from __future__ import annotations

import math
import re
import unicodedata

# ---------------------------------------------------------------- budget


def select_within_budget(candidates: list[dict], budget: int, max_items: int = 8) -> list[dict]:
    """Au plus `max_items` produits, un par catégorie, par pertinence décroissante, sans jamais dépasser le budget."""
    chosen, used, total = [], set(), 0
    for c in sorted(candidates, key=lambda c: c["score"], reverse=True):
        if len(chosen) >= max_items:
            break
        if c["category_id"] in used or total + c["price"] > budget:
            continue
        chosen.append(c)
        used.add(c["category_id"])
        total += c["price"]
    return chosen


MAX_FOOTPRINT_RATIO = 0.45


def check_proposal(budget: int, surface_m2: float | None, items: list[dict]) -> dict:
    """Contrôle automatique avant envoi (section 4.3) : budget respecté, dimensions compatibles."""
    alerts = []
    total = sum(i["price"] * i["quantity"] for i in items)
    if not items:
        alerts.append({"level": "error", "code": "empty", "message": "La proposition ne contient aucun produit."})
    if total > budget:
        alerts.append(
            {
                "level": "error",
                "code": "budget",
                "message": f"Le total ({total} DT) dépasse le budget ({budget} DT) de {total - budget} DT.",
            }
        )
    if surface_m2 and surface_m2 > 0:
        room_cm2 = surface_m2 * 10_000
        room_side = math.sqrt(room_cm2)
        footprint = 0
        for i in items:
            w, d = i.get("width_cm") or 0, i.get("depth_cm") or 0
            footprint += w * d * i["quantity"]
            longest = max(w, d)
            if longest > room_side * 1.4:
                alerts.append(
                    {"level": "error", "code": "dimension", "message": f"« {i['name']} » ({longest} cm) est trop grand pour la pièce."}
                )
        ratio_ = footprint / room_cm2
        if ratio_ > MAX_FOOTPRINT_RATIO:
            alerts.append(
                {
                    "level": "warning",
                    "code": "footprint",
                    "message": f"Le mobilier occupe environ {round(ratio_ * 100)} % du sol (au-delà de {round(MAX_FOOTPRINT_RATIO * 100)} %).",
                }
            )
    return {"ok": not any(a["level"] == "error" for a in alerts), "total": total, "remaining": budget - total, "alerts": alerts}


# ---------------------------------------------------------------- statuts

TRANSITIONS = {
    "AI_DRAFT": ["IN_REVIEW", "ACCEPTED", "REJECTED"],  # sans architecte : le client peut accepter directement
    "IN_REVIEW": ["SENT"],
    "SENT": ["ACCEPTED", "CHANGES_REQUESTED", "REJECTED"],
    "CHANGES_REQUESTED": ["IN_REVIEW"],
    "ACCEPTED": [],
    "REJECTED": [],
}


def can_transition(src: str, dst: str) -> bool:
    return dst in TRANSITIONS.get(src, [])


# ---------------------------------------------------------------- couleurs

NAMED_COLORS = {
    "blanc": "#F5F3EF",
    "blanc cassé": "#EFE9DF",
    "beige": "#D9C7A7",
    "sable": "#CDB891",
    "taupe": "#8B7D6B",
    "gris": "#9A9A9A",
    "gris clair": "#C9C9C7",
    "anthracite": "#3E4043",
    "noir": "#1E1E1E",
    "bois": "#A47148",
    "terracotta": "#C46A4A",
    "rouge": "#B23A3A",
    "rose": "#D9A5A0",
    "orange": "#D9822B",
    "jaune": "#E3C35A",
    "moutarde": "#C9A227",
    "vert": "#6B8E5A",
    "sauge": "#9CAF88",
    "vert olive": "#7A7A45",
    "bleu": "#4A6FA5",
    "bleu nuit": "#1F2E4A",
    "turquoise": "#3FA7A3",
    "violet": "#7D5BA6",
    "marron": "#6B4A33",
}
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def color_name_to_hex(name: str) -> str | None:
    n = (name or "").strip().lower()
    if HEX_RE.match(n):
        return n.upper()
    return NAMED_COLORS.get(n)


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    v = int(h.lstrip("#"), 16)
    return (v >> 16) & 255, (v >> 8) & 255, v & 255


def color_distance(a: str, b: str) -> float:
    return math.dist(hex_to_rgb(a), hex_to_rgb(b))


# ---------------------------------------------------------------- indicateurs


def ratio(num: float, den: float):
    return round(num / den * 100, 1) if den > 0 else None


def mean(xs):
    xs = list(xs)
    return round(sum(xs) / len(xs), 2) if xs else None


def percentile(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    idx = min(len(xs) - 1, math.ceil(p / 100 * len(xs)) - 1)
    return xs[max(0, idx)]


def meets_target(value, target):
    if value is None or not target:
        return None
    op, v = target
    return value >= v if op == ">=" else value <= v if op == "<=" else value < v


def citation_validity(messages: list[dict]):
    cited = sum(m["cited"] for m in messages)
    rejected = sum(m["rejected"] for m in messages)
    return {"rate": ratio(cited, cited + rejected), "sample": cited + rejected}


# ---------------------------------------------------------------- évaluation RAG


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


MENTION_RE = re.compile(
    r"(?:^|\n|[-*•]\s*)\**([A-Za-zÀ-ÿ0-9][^\n:—–(]{2,70}?)\**\s*(?:[—–:-]|\()\s*(?:environ\s+|~\s*)?(\d{1,3}(?:[\s\u202f.]\d{3})+|\d+)\s*(?:DT|dinars|TND)",
    re.IGNORECASE,
)


def extract_mentions(text: str) -> list[dict]:
    """Couples « nom — prix DT » écrits librement par l'agent (évaluation sans RAG)."""
    out = []
    for m in MENTION_RE.finditer(text):
        name = re.sub(r"^\d+[.)]\s*", "", m.group(1)).strip()
        price = int(re.sub(r"[\s\u202f.]", "", m.group(2)))
        if name:
            out.append({"name": name, "price": price})
    return out


def match_mention(mention: dict, catalog: list[dict]):
    n = norm(mention["name"])
    if len(n) < 3:
        return None
    for p in catalog:
        pn = norm(p["name"])
        if pn == n or (len(n) >= 8 and (n in pn or pn in n)):
            return p if p["price"] == mention["price"] else None
    return None


def score_mentions(mentions: list[dict], catalog: list[dict], budget: int) -> dict:
    unique = {norm(m["name"]): m for m in mentions}
    items = list(unique.values())
    existing = [m for m in items if match_mention(m, catalog)]
    total = sum(m["price"] for m in items)
    return {"mentioned": len(items), "existing": len(existing), "total": total, "within_budget": total <= budget}
