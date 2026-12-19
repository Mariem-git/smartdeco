"""Client pour un modèle de langage compatible OpenAI (Groq, OpenAI, Mistral, Ollama…), avec appels de fonctions."""

from __future__ import annotations

import httpx
from django.utils.translation import gettext as _

from smartdeco.core.errors import ServiceUnavailable

from .settings import ai_setting


def chat(
    messages: list[dict], tools: list[dict] | None = None, model: str | None = None, temperature: float = 0.3, max_tokens: int = 2000
) -> dict:
    base = ai_setting("LLM_BASE_URL").rstrip("/")
    key = ai_setting("LLM_API_KEY")
    if not key and "localhost" not in base and "127.0.0.1" not in base:
        raise ServiceUnavailable(_("Aucun modèle de langage configuré (LLM_API_KEY)"))
    model_id = model or ai_setting("LLM_MODEL")
    payload = {"model": model_id, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if "gpt-oss" in model_id:
        # Modèle qui raisonne avant de répondre : le raisonnement compte dans max_tokens, on le garde court.
        payload["reasoning_effort"] = "low"
    if tools:
        payload.update(tools=tools, tool_choice="auto")
    try:
        headers = {"authorization": f"Bearer {key}"} if key else {}
        r = httpx.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=60)
    except httpx.HTTPError as exc:
        raise ServiceUnavailable(f"Modèle de langage injoignable : {exc}") from exc
    if r.status_code >= 400:
        raise ServiceUnavailable(f"Modèle de langage indisponible ({r.status_code}) {r.text[:200]}")
    msg = r.json()["choices"][0]["message"]
    return {"content": msg.get("content"), "tool_calls": msg.get("tool_calls") or []}
