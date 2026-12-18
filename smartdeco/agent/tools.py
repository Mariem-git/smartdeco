"""
Outils de l'agent (section 5.3), exposés au modèle par appels de fonctions.
Ils s'exécutent avec les droits du client connecté, via les mêmes services que l'API :
l'agent n'a aucun accès direct à la base.
"""

from __future__ import annotations

import json

from django.utils.translation import gettext as _

from smartdeco.ai import services as ai
from smartdeco.catalog.models import Product
from smartdeco.catalog.services import recommend, summary
from smartdeco.core.access import load_project
from smartdeco.projects import services as projects
from smartdeco.projects.models import Image, Project
from smartdeco.proposals.services import request_architect

from .models import Conversation

ARR = {"type": "array", "items": {"type": "string"}}
FIELDS = {
    "room_type": {"type": "string", "description": "salon, chambre, cuisine, salle de bain, bureau…"},
    "budget": {"type": "integer", "description": "Budget en DT"},
    "style": {"type": "string", "description": "ambiance ou style (chaleureux, scandinave, bohème…)"},
    "surface": {"type": "number", "description": "surface approximative en m²"},
    "keep_furniture": ARR,
    "liked_colors": ARR,
    "avoid_colors": ARR,
    "wishes": {"type": "string"},
}


def _fn(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOL_DEFS = [
    _fn(
        "create_project",
        "Crée le projet du client à partir des champs extraits. Uniquement après confirmation explicite du client.",
        {
            "client_confirmed": {"type": "boolean", "description": "true seulement si le client a confirmé le résumé"},
            "name": {"type": "string"},
            **FIELDS,
        },
        ["client_confirmed", "name", "budget", "style"],
    ),
    _fn(
        "update_project",
        "Complète ou corrige le projet. Uniquement après confirmation du client.",
        {"client_confirmed": {"type": "boolean"}, "project_id": {"type": "string"}, **FIELDS},
        ["client_confirmed", "project_id"],
    ),
    _fn(
        "analyze_photo",
        "Analyse la photo : type de pièce, couleurs dominantes, style actuel, surface estimée.",
        {"image_id": {"type": "string", "description": 'id de l\'image, ou "pending" pour la photo jointe avant création du projet'}},
        ["image_id"],
    ),
    _fn(
        "search_catalog",
        "Recherche RAG de produits réels du catalogue. Seule source autorisée de produits, prix et liens.",
        {
            "text": {"type": "string", "description": "besoin en langage naturel (ex. « table basse bois clair »)"},
            "budget": {"type": "integer", "description": "budget maximum total en DT"},
            "style": {"type": "string"},
            "color": {"type": "string"},
            "max_width_cm": {"type": "integer"},
            "max_depth_cm": {"type": "integer"},
            "limit": {"type": "integer", "description": "nombre maximum de produits (défaut 5)"},
        },
        ["text", "budget"],
    ),
    _fn(
        "generate_draft",
        "Lance le brouillon IA du projet (palette, murs recolorés, produits, note). Renvoie un job_id.",
        {"project_id": {"type": "string"}},
        ["project_id"],
    ),
    _fn(
        "request_architect",
        "Passe le projet en mode « avec architecte » (attribution automatique). Uniquement si le client le souhaite.",
        {"project_id": {"type": "string"}},
        ["project_id"],
    ),
]
VISITOR_TOOLS = [t for t in TOOL_DEFS if t["function"]["name"] == "search_catalog"]


class ToolArgError(ValueError):
    pass


def _int(v, name, lo=None, hi=None):
    try:
        n = int(v)
    except (TypeError, ValueError) as exc:
        raise ToolArgError(f"{name} doit être un entier") from exc
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        raise ToolArgError(f"{name} hors limites")
    return n


def _project_fields(a: dict, partial: bool) -> dict:
    out = {}
    if "name" in a and a["name"]:
        out["name"] = str(a["name"])[:120]
    if a.get("room_type"):
        out["room_type"] = str(a["room_type"])[:40]
    if a.get("budget") is not None:
        out["budget"] = _int(a["budget"], "budget", 50)
    if a.get("style"):
        out["style"] = str(a["style"])[:40]
    if a.get("surface") is not None:
        s = float(a["surface"])
        if not 0 < s <= 500:
            raise ToolArgError(_("surface hors limites"))
        out["surface"] = s
    for k in ("keep_furniture", "liked_colors", "avoid_colors"):
        if a.get(k) is not None:
            out[k] = [str(x)[:80] for x in a[k]][:20]
    if a.get("wishes") is not None:
        out["wishes"] = str(a["wishes"])[:2000]
    if not partial:
        missing = [k for k in ("name", "budget", "style") if k not in out]
        if missing:
            raise ToolArgError(f"champs manquants : {', '.join(missing)}")
    return out


def run_tool(name: str, raw_args: str, ctx: dict) -> dict:
    """ctx : user (None = visiteur), conversation (Conversation), project_id, state (dict modifié sur place)."""
    try:
        args = json.loads(raw_args or "{}")
    except json.JSONDecodeError:
        return {"result": {"error": "Arguments JSON invalides"}}
    user, state = ctx["user"], ctx["state"]
    if not user and name != "search_catalog":
        return {"result": {"error": "Mode visiteur : créez un compte pour enregistrer un projet."}}

    if name == "create_project":
        if not args.get("client_confirmed"):
            return {"result": {"error": "Demande d'abord la confirmation explicite du client."}}
        if ctx["project_id"]:
            return {"result": {"error": "Un projet existe déjà, utilise update_project.", "project_id": ctx["project_id"]}}
        project = projects.create_project(user, _project_fields(args, partial=False))
        pending = state.get("pending_image")
        if pending:
            Image.objects.create(
                project=project,
                file=pending["key"],
                type=Image.Type.ORIGINAL,
                width=pending.get("width"),
                height=pending.get("height"),
                meta={"hash": pending.get("hash")},
            )
            state["pending_image"] = None
        Conversation.objects.filter(pk=ctx["conversation"].pk).update(project=project, status=Conversation.Status.PROJECT_CREATED)
        return {"result": {"project_id": project.id, "name": project.name}, "project_id": project.id}

    if name == "update_project":
        if not args.get("client_confirmed"):
            return {"result": {"error": "Demande d'abord la confirmation explicite du client."}}
        p = projects.update_project(user, _int(args.get("project_id"), "project_id"), _project_fields(args, partial=True), source="agent")
        return {"result": {"project_id": p.id, "name": p.name, "budget": p.budget, "style": p.style, "room_type": p.room_type}}

    if name == "analyze_photo":
        image_id = str(args.get("image_id", ""))
        if image_id == "pending":
            if not state.get("pending_image"):
                return {"result": {"error": "Aucune photo jointe"}}
            key = state["pending_image"]["key"]
        else:
            image = Image.objects.filter(pk=_int(image_id, "image_id")).first()
            if not image:
                return {"result": {"error": "Image introuvable"}}
            load_project(user, image.project_id, "write")
            key = image.file
        analysis = ai.analyze(key)
        if ctx["project_id"]:
            Project.objects.filter(pk=ctx["project_id"]).update(analysis=analysis)
        return {
            "result": {
                "room_type": analysis["room_type"],
                "current_style": analysis["current_style"],
                "dominant_colors": [c.get("name") or c["hex"] for c in analysis["dominant_colors"]],
                "estimated_surface_m2": analysis["estimated_surface_m2"],
            }
        }

    if name == "search_catalog":
        text = str(args.get("text") or "").strip()
        if len(text) < 2:
            raise ToolArgError(_("text obligatoire"))
        budget = _int(args.get("budget"), "budget", 1)
        limit = _int(args.get("limit", 5), "limit", 1, 10)
        try:
            products = recommend(
                text=" ".join(x for x in (text, args.get("style"), args.get("color")) if x),
                budget=budget,
                style_name=args.get("style"),
                max_width_cm=args.get("max_width_cm"),
                max_depth_cm=args.get("max_depth_cm"),
                limit=limit,
            )
        except Exception:  # noqa: BLE001 — repli sans service d'embedding : filtres classiques
            qs = Product.objects.select_related("category").filter(active=True, stock__gt=0, price__lte=budget)
            if args.get("style"):
                qs = qs.filter(styles__name__iexact=args["style"])
            products = [summary(p) for p in qs[:limit]]
        kept, total = [], 0
        for p in products:  # respect strict du budget, même en repli
            if total + p["price"] <= budget:
                kept.append(p)
                total += p["price"]
        state["cited_product_ids"] = sorted({*state.get("cited_product_ids", []), *(str(p["id"]) for p in kept)})
        if not kept:
            return {"result": {"products": [], "message": "Aucun produit trouvé : propose d'élargir les critères."}}
        return {
            "result": {
                "products": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "price": p["price"],
                        "category": p["category"],
                        "color": p["color"],
                        "material": p["material"],
                        "dimensions_cm": [p["width_cm"], p["depth_cm"], p["height_cm"]],
                    }
                    for p in kept
                ],
                "total": total,
            }
        }

    if name == "generate_draft":
        job = projects.start_draft(user, _int(args.get("project_id"), "project_id"))
        return {"result": {"job_id": job.id, "status": job.status}}

    if name == "request_architect":
        p = request_architect(user, _int(args.get("project_id"), "project_id"))
        return {"result": {"project_id": p.id, "status": p.status, "mode": p.mode}}

    return {"result": {"error": f"Outil inconnu : {name}"}}
