"""Paramètres IA modifiables par l'admin (section 4.6) et quotas journaliers, stockés dans Redis (cache Django)."""

from __future__ import annotations

import datetime as dt

from django.conf import settings
from django.core.cache import cache

from .errors import QuotaExceeded

KEY = "settings:ai"


def default_settings() -> dict:
    ai = settings.AI
    return {
        "llm_model": ai["LLM_MODEL"],
        "drafts_per_day": ai["QUOTA_DRAFTS_PER_DAY"],
        "agent_messages_per_day": ai["QUOTA_AGENT_MESSAGES_PER_DAY"],
        "visitor_messages_per_day": ai["QUOTA_VISITOR_MESSAGES_PER_DAY"],
        "render_enabled": False,
        "agent_system_prompt": "",
    }


def get_ai_settings() -> dict:
    try:
        stored = cache.get(KEY) or {}
    except Exception:  # noqa: BLE001 — Redis indisponible : valeurs par défaut
        stored = {}
    return {**default_settings(), **stored}


def update_ai_settings(patch: dict) -> dict:
    current = get_ai_settings()
    for key in ("drafts_per_day", "agent_messages_per_day", "visitor_messages_per_day"):
        if key in patch:
            patch[key] = max(0, min(5000, int(patch[key])))
    if "agent_system_prompt" in patch:
        patch["agent_system_prompt"] = str(patch["agent_system_prompt"])[:8000]
    if "render_enabled" in patch:
        patch["render_enabled"] = bool(patch["render_enabled"])
    new = {**current, **{k: v for k, v in patch.items() if k in current}}
    cache.set(KEY, new, None)
    return new


def consume_quota(scope: str, subject: str, limit: int) -> dict:
    """Compteur journalier ; lève 429 si la limite est dépassée."""
    key = f"quota:{scope}:{subject}:{dt.date.today().isoformat()}"
    cache.add(key, 0, 26 * 3600)
    count = cache.incr(key)
    if count > limit:
        cache.decr(key)
        msg = (
            f"Vous avez atteint votre quota de {limit} brouillons aujourd'hui."
            if scope == "draft"
            else f"Vous avez atteint la limite de {limit} messages aujourd'hui."
        )
        raise QuotaExceeded(msg)
    return {"used": count, "limit": limit}
