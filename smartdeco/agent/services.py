"""Agent conseiller (section 5) : conversation, boucle d'appels d'outils, contrôle des citations, historique."""

from __future__ import annotations

import hashlib
import json

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils.translation import gettext as _

from smartdeco.ai import llm, storage
from smartdeco.catalog.models import Product
from smartdeco.core.errors import BadRequest, Forbidden, NotFound
from smartdeco.core.runtime import consume_quota, get_ai_settings
from smartdeco.projects.services import upload_image

from .models import Conversation, Message, initial_state
from .prompt import extract_citation_ids, is_clarifying_question, render_citations, system_prompt
from .tools import TOOL_DEFS, VISITOR_TOOLS, run_tool

MAX_TOOL_ROUNDS = 6
HISTORY_LIMIT = 40
MAX_MESSAGE = 4000


def rag_enabled() -> bool:
    """AGENT_RAG=off sert uniquement à l'évaluation (axe 12.2) : plus de search_catalog ni de contrôle des citations."""
    return settings.AI["AGENT_RAG"]


def _owns(conv: Conversation, user, visitor_id) -> bool:
    if user is not None:
        return conv.user_id == user.id
    return bool(conv.visitor_id) and conv.visitor_id == visitor_id


def load_conversation(user, visitor_id, conv_id) -> Conversation:
    conv = Conversation.objects.filter(pk=conv_id).first()
    if not conv:
        raise NotFound(_("Conversation introuvable"))
    if not _owns(conv, user, visitor_id):
        raise Forbidden(_("Accès refusé"))
    return conv


def open_conversation(user, visitor_id, project_id=None) -> Conversation:
    if user is not None and not user.is_client:
        raise Forbidden(_("L'agent conseiller est réservé aux clients"))
    if user is None and not visitor_id:
        raise BadRequest(_("Visiteur non identifié"))
    if project_id and user is not None:
        from smartdeco.core.access import load_project

        load_project(user, project_id, "write")
    return Conversation.objects.create(
        user=user, visitor_id="" if user else visitor_id, project_id=project_id if user else None, state=initial_state()
    )


def list_conversations(user):
    convs = (
        Conversation.objects.filter(user=user)
        .select_related("project")
        .annotate(n=Count("messages", filter=Q(messages__role__in=["CLIENT", "AGENT"]) & ~Q(messages__content="")))
        .order_by("-created_at")
    )
    out = []
    for c in convs:
        first = c.messages.filter(role=Message.Role.CLIENT).order_by("created_at").first()
        out.append(
            {
                "id": c.id,
                "created_at": c.created_at,
                "status": c.status,
                "project": c.project,
                "title": first.content.split("\n")[0][:80] if first else "Nouvelle conversation",
                "message_count": c.n,
                "rating": (c.state or {}).get("rating"),
            }
        )
    return out


def rate_conversation(user, visitor_id, conv_id, rating: int):
    conv = load_conversation(user, visitor_id, conv_id)
    if not 1 <= int(rating) <= 5:
        raise BadRequest(_("Note entre 1 et 5"))
    conv.state = {**initial_state(), **(conv.state or {}), "rating": int(rating)}
    conv.save(update_fields=["state"])
    return {"id": conv.id, "rating": int(rating)}


def history(user, visitor_id, conv_id) -> dict:
    conv = load_conversation(user, visitor_id, conv_id)
    msgs = conv.messages.filter(role__in=["CLIENT", "AGENT"]).exclude(content="")
    return {"conversation": conv, "messages": [message_dict(m) for m in msgs]}


def message_dict(m: Message) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "created_at": m.created_at.isoformat(),
        "products": (m.tool_call or {}).get("cited", []),
    }


def delete_conversation(user, visitor_id, conv_id):
    load_conversation(user, visitor_id, conv_id).delete()


def _llm_history(messages) -> list[dict]:
    """Reconstruit l'historique au format du modèle (messages client, agent, appels et résultats d'outils)."""
    out = []
    for m in messages:
        tc = m.tool_call or {}
        if m.role == Message.Role.CLIENT:
            out.append({"role": "user", "content": m.content})
        elif m.role == Message.Role.AGENT:
            msg = {"role": "assistant", "content": tc.get("raw", m.content) or None}
            if tc.get("calls"):
                msg["tool_calls"] = tc["calls"]
            out.append(msg)
        elif m.role == Message.Role.TOOL and tc.get("id"):
            out.append({"role": "tool", "tool_call_id": tc["id"], "content": m.content})
    while out and out[0]["role"] == "tool":  # jamais de résultat d'outil orphelin après troncature
        out.pop(0)
    return out


def send_message(user, visitor_id, conv_id, content: str, photo: bytes | None = None) -> dict:
    conv = load_conversation(user, visitor_id, conv_id)
    content = (content or "").strip()[:MAX_MESSAGE]
    if not content and not photo:
        raise BadRequest(_("Message vide"))
    s = get_ai_settings()
    if user is not None:
        consume_quota("agent", str(user.id), s["agent_messages_per_day"])
    else:
        consume_quota("visitor", visitor_id or "anon", s["visitor_messages_per_day"])

    state = {**initial_state(), **(conv.state or {})}
    if photo and user is not None:
        if conv.project_id:
            img = upload_image(user, conv.project_id, photo)
            content += f"\n[Photo jointe : image_id={img.id}]"
        elif not user.photo_consent:
            content += "\n[Le client a tenté de joindre une photo, mais n'a pas donné son consentement dans son profil.]"
        else:
            data, w, h = storage.normalize_upload(photo)
            digest = hashlib.sha256(data).hexdigest()
            key = storage.write_bytes(f"conversations/{conv.id}/{digest[:16]}.webp", data)
            state["pending_image"] = {"key": key, "width": w, "height": h, "hash": digest}
            content += "\n[Photo jointe]"
    Message.objects.create(conversation=conv, role=Message.Role.CLIENT, content=content)
    return run_agent(user, conv, state, conv.project_id)


def run_agent(user, conv: Conversation, state: dict, project_id) -> dict:
    rag = rag_enabled()
    s = get_ai_settings()
    tools = TOOL_DEFS if user is not None else VISITOR_TOOLS
    if not rag:
        tools = [t for t in tools if t["function"]["name"] != "search_catalog"]

    final = ""
    for _round in range(MAX_TOOL_ROUNDS):
        recent = list(conv.messages.order_by("-created_at", "-id")[:HISTORY_LIMIT])[::-1]
        messages = [
            {
                "role": "system",
                "content": system_prompt(
                    is_visitor=user is None, state=state, project_id=project_id, profile=user, extra=s["agent_system_prompt"], rag=rag
                ),
            },
            *_llm_history(recent),
        ]
        res = llm.chat(messages, tools=tools, model=s["llm_model"])
        if not res["tool_calls"]:
            final = res["content"] or ""
            break
        Message.objects.create(
            conversation=conv, role=Message.Role.AGENT, content="", tool_call={"calls": res["tool_calls"], "raw": res["content"]}
        )
        for call in res["tool_calls"]:
            fname = call["function"]["name"]
            try:
                outcome = run_tool(
                    fname,
                    call["function"].get("arguments") or "{}",
                    {"user": user, "conversation": conv, "project_id": project_id, "state": state},
                )
                result = outcome["result"]
                if outcome.get("project_id"):
                    project_id = outcome["project_id"]
            except Exception as exc:  # noqa: BLE001 — l'erreur est rendue au modèle, qui peut se corriger
                result = {"error": getattr(exc, "message", None) or str(exc) or "Échec de l'outil"}
            Message.objects.create(
                conversation=conv,
                role=Message.Role.TOOL,
                content=json.dumps(result, ensure_ascii=False, default=str),
                tool_call={"id": call.get("id"), "name": fname, "arguments": call["function"].get("arguments")},
            )

    if not final:
        final = "Je n'ai pas pu terminer cette étape. Pouvez-vous reformuler votre demande ?"

    # Contrôle avant affichage : seuls les produits renvoyés par search_catalog sont cités, avec les données de la base.
    if rag:
        ids = [i for i in extract_citation_ids(final) if i.isdigit()]
        products = {
            str(p.id): {"id": p.id, "name": p.name, "price": p.price, "buy_url": p.buy_url}
            for p in Product.objects.filter(id__in=ids, active=True)
        }
        rendered = render_citations(final, set(state.get("cited_product_ids", [])), products)
    else:
        rendered = {"text": final, "cited": [], "rejected": 0}

    if not project_id and is_clarifying_question(rendered["text"]):
        state["questions_asked"] = state.get("questions_asked", 0) + 1

    with transaction.atomic():
        msg = Message.objects.create(
            conversation=conv,
            role=Message.Role.AGENT,
            content=rendered["text"],
            tool_call={"raw": final, "cited": rendered["cited"], "rejected_citations": rendered["rejected"]},
        )
        fresh = Conversation.objects.select_for_update().get(pk=conv.pk)
        fresh.state = state
        if project_id:
            fresh.project_id = project_id
        fresh.save(update_fields=["state", "project"])
    return {"message": message_dict(msg), "project_id": project_id, "state": {"questions_asked": state.get("questions_asked", 0)}}


def correct_message(user, visitor_id, conv_id, message_id, content: str) -> dict:
    """« Corriger une réponse » : le client corrige l'un de ses messages, la suite est régénérée."""
    conv = load_conversation(user, visitor_id, conv_id)
    content = (content or "").strip()[:MAX_MESSAGE]
    if not content:
        raise BadRequest(_("Message vide"))
    msg = conv.messages.filter(pk=message_id, role=Message.Role.CLIENT).first()
    if not msg:
        raise NotFound(_("Message introuvable"))
    with transaction.atomic():
        conv.messages.filter(Q(created_at__gt=msg.created_at) | Q(created_at=msg.created_at, id__gt=msg.id)).delete()
        msg.content = content
        msg.save(update_fields=["content"])
    state = {**initial_state(), **(conv.state or {})}
    return run_agent(user, conv, state, conv.project_id)
