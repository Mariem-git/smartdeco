from django import template
from django.utils.safestring import mark_safe

from smartdeco.catalog.illustrations import product_svg

register = template.Library()

CLASSES = {
    "ACCEPTED": "ok",
    "DONE": "ok",
    "ACTIVE": "ok",
    "DRAFT_READY": "ok",
    "SENT": "warn",
    "PROPOSAL_SENT": "warn",
    "IN_REVIEW": "warn",
    "CHANGES_REQUESTED": "warn",
    "DRAFTING": "warn",
    "RUNNING": "warn",
    "QUEUED": "warn",
    "PENDING": "warn",
    "REJECTED": "err",
    "FAILED": "err",
    "SUSPENDED": "err",
    "ARCHIVED": "grey",
    "AI_DRAFT": "",
}


@register.filter
def status_class(value):
    return CLASSES.get(str(value), "")


@register.filter
def get(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def unit(value, u):
    if value is None:
        return "—"
    return f"{value}{' ' if u in ('s', '%') else ''}{u}" if u else f"{value}"


@register.simple_tag
def product_illustration(p):
    """Dessin du produit (catégorie + couleur) quand le fournisseur n'a pas fourni de photo."""
    return mark_safe(product_svg(p.category.name if p.category_id else "", p.color_hex or "", p.name))
