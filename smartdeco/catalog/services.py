"""Catalogue : recherche (filtres + sémantique pgvector), recommandation sous contraintes, embeddings, import CSV."""

from __future__ import annotations

import csv
import io
import logging
import re

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _
from pgvector.django import CosineDistance

from smartdeco.ai import services as ai
from smartdeco.core.domain import HEX_RE, color_distance, color_name_to_hex, select_within_budget
from smartdeco.core.errors import BadRequest

from .models import Category, Product, ProductStyle, Style

log = logging.getLogger(__name__)


def product_text(p: Product) -> str:
    """Fiche texte d'un produit utilisée pour l'embedding et le RAG (section 5.4)."""
    dims = f"{p.width_cm}x{p.depth_cm}x{p.height_cm} cm" if p.width_cm and p.depth_cm and p.height_cm else ""
    styles = ", ".join(s.name for s in p.styles.all()) if p.pk else ""
    parts = [p.name, p.category.name if p.category_id else "", styles, p.material, p.color, dims, f"{p.price} DT", p.description]
    return " | ".join(x for x in parts if x)


def summary(p: Product, score: float | None = None) -> dict:
    d = {
        "id": p.id,
        "name": p.name,
        "price": p.price,
        "buy_url": p.buy_url,
        "image": p.image,
        "category": p.category.name,
        "color": p.color,
        "color_hex": p.color_hex,
        "material": p.material,
        "width_cm": p.width_cm,
        "depth_cm": p.depth_cm,
        "height_cm": p.height_cm,
    }
    if score is not None:
        d["score"] = round(float(score), 4)
    return d


def search(params: dict, include_inactive: bool = False):
    """Filtres classiques ; si `q` est fourni, recherche sémantique puis repli mots-clés."""
    qs = Product.objects.select_related("category").prefetch_related("styles")
    if not include_inactive:
        qs = qs.filter(active=True)
    if params.get("category"):
        qs = qs.filter(category_id=params["category"])
    if params.get("style"):
        qs = qs.filter(styles__name__iexact=params["style"])
    for field in ("color", "material"):
        if params.get(field):
            qs = qs.filter(**{f"{field}__icontains": params[field]})
    if params.get("min_price") not in (None, ""):
        qs = qs.filter(price__gte=int(params["min_price"]))
    if params.get("max_price") not in (None, ""):
        qs = qs.filter(price__lte=int(params["max_price"]))
    if params.get("max_width") not in (None, ""):
        qs = qs.filter(width_cm__lte=int(params["max_width"]))
    if params.get("max_depth") not in (None, ""):
        qs = qs.filter(depth_cm__lte=int(params["max_depth"]))
    if params.get("in_stock"):
        qs = qs.filter(stock__gt=0)
    qs = qs.distinct()
    q = (params.get("q") or "").strip()
    if not q:
        return list(qs.order_by("-created_at"))
    try:
        vec = ai.embed_text(q)
        ranked = list(qs.filter(embedding__isnull=False).annotate(dist=CosineDistance("embedding", vec)).order_by("dist")[:200])
        # En mode léger, l'embedding est approximatif : on garde les résultats qui partagent au moins un mot.
        words = [w for w in re.split(r"[\s,;]+", q.lower()) if len(w) > 2]
        if ranked and words:
            hit = [p for p in ranked if any(w in product_text(p).lower() for w in words)]
            if hit:
                return hit
    except Exception as exc:  # noqa: BLE001
        log.warning("Recherche sémantique indisponible : %s", exc)
    words = [w for w in re.split(r"[\s,;]+", q.lower()) if len(w) > 2]
    if not words:
        return list(qs)
    cond = Q()
    for w in words:
        cond |= (
            Q(name__icontains=w)
            | Q(description__icontains=w)
            | Q(material__icontains=w)
            | Q(color__icontains=w)
            | Q(category__name__icontains=w)
        )
    found = list(qs.filter(cond)[:300])
    fields = lambda p: f"{p.name} {p.description} {p.material} {p.color} {p.category.name}".lower()  # noqa: E731
    found.sort(key=lambda p: -sum(w in fields(p) for w in words))
    return found


def recommend(
    text: str,
    budget: int,
    style_name: str | None = None,
    color_hexes: list[str] | None = None,
    avoid_colors: list[str] | None = None,
    max_width_cm: int | None = None,
    max_depth_cm: int | None = None,
    exclude_ids: list[int] | None = None,
    limit: int = 8,
) -> list[dict]:
    """
    Recommandation (section 6) : recherche vectorielle CLIP puis filtres stricts de budget,
    de dimensions et de stock. Seuls des produits réels de la base sont renvoyés.
    """
    vec = ai.embed_text(text)
    qs = Product.objects.select_related("category").filter(active=True, stock__gt=0, embedding__isnull=False, price__lte=budget)
    if max_width_cm:
        qs = qs.filter(Q(width_cm__isnull=True) | Q(width_cm__lte=max_width_cm))
    if max_depth_cm:
        qs = qs.filter(Q(depth_cm__isnull=True) | Q(depth_cm__lte=max_depth_cm))
    if exclude_ids:
        qs = qs.exclude(id__in=exclude_ids)
    rows = list(qs.annotate(dist=CosineDistance("embedding", vec)).order_by("dist")[:120])

    avoid = [h for h in (color_name_to_hex(c) for c in (avoid_colors or [])) if h]
    boost = set(ProductStyle.objects.filter(style__name__iexact=style_name).values_list("product_id", flat=True)) if style_name else set()
    candidates = []
    for p in rows:
        if p.color_hex and any(color_distance(a, p.color_hex) <= 60 for a in avoid):
            continue
        score = 1 - float(p.dist)
        if p.id in boost:
            score += 0.05
        if p.color_hex and color_hexes:
            best = min(color_distance(c, p.color_hex) for c in color_hexes)
            score += max(0.0, 0.05 - best / 4000)
        candidates.append({"product": p, "price": p.price, "category_id": p.category_id, "score": score})
    return [summary(c["product"], c["score"]) for c in select_within_budget(candidates, budget, limit)]


def embed_product(product: Product) -> None:
    """Calcule et enregistre l'embedding (une fois, à l'import ou à la modification)."""
    product.embedding = ai.embed_product(product_text(product), product.image or None)
    Product.objects.filter(pk=product.pk).update(embedding=product.embedding)


def safe_embed(product: Product) -> None:
    try:
        embed_product(product)
    except Exception as exc:  # noqa: BLE001 — sera rattrapé par la tâche embed_missing
        log.warning("Embedding différé pour %s : %s", product.pk, exc)


def save_product(data: dict, style_ids: list[int] | None, product: Product | None = None) -> Product:
    text_fields = {"name", "description", "material", "color", "images"}
    changed = product is None or any(k in data for k in text_fields) or style_ids is not None
    with transaction.atomic():
        product = product or Product()
        for k, v in data.items():
            setattr(product, k, v)
        if product.color and not product.color_hex:
            product.color_hex = color_name_to_hex(product.color) or ""
        product.save()
        if style_ids is not None:
            product.styles.set(Style.objects.filter(id__in=style_ids))
    if changed:
        safe_embed(product)
    return product


CSV_COLUMNS = "name,description,price,width_cm,depth_cm,height_cm,material,color,color_hex,stock,supplier,buy_url,images,category,styles"


def import_csv(content: str) -> dict:
    """
    Import CSV du catalogue. Colonnes : name,description,price,width_cm,depth_cm,height_cm,material,color,
    color_hex,stock,supplier,buy_url,images,category,styles (images et styles séparés par « ; »).
    """
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise BadRequest(_("CSV illisible"))
    reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
    report = {"created": 0, "updated": 0, "errors": []}

    def as_int(v):
        try:
            return round(float(v)) if v not in (None, "") else None
        except ValueError:
            return None

    for line, row in enumerate(reader, start=2):
        try:
            name = (row.get("name") or "").strip()
            price = as_int(row.get("price"))
            if not name or price is None:
                raise ValueError("nom ou prix manquant")
            category, _created = Category.objects.get_or_create(name=(row.get("category") or "").strip() or "Divers")
            styles = []
            for s in filter(None, (x.strip() for x in (row.get("styles") or "").split(";"))):
                styles.append(Style.objects.get_or_create(name=s, defaults={"keywords": [s.lower()]})[0].id)
            hex_ = row.get("color_hex") or ""
            data = {
                "name": name,
                "description": row.get("description") or "",
                "price": price,
                "width_cm": as_int(row.get("width_cm")),
                "depth_cm": as_int(row.get("depth_cm")),
                "height_cm": as_int(row.get("height_cm")),
                "material": row.get("material") or "",
                "color": row.get("color") or "",
                "color_hex": hex_.upper() if HEX_RE.match(hex_) else (color_name_to_hex(row.get("color") or "") or ""),
                "stock": as_int(row.get("stock")) or 0,
                "supplier": row.get("supplier") or "",
                "buy_url": row.get("buy_url") or "",
                "images": [x.strip() for x in (row.get("images") or "").split(";") if x.strip()],
                "category": category,
            }
            existing = Product.objects.filter(name=name, supplier=data["supplier"]).first()
            save_product(data, styles, existing)
            report["updated" if existing else "created"] += 1
        except Exception as exc:  # noqa: BLE001
            report["errors"].append({"line": line, "message": str(exc)})
    return report
