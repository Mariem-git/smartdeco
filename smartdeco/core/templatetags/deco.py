from django import template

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
