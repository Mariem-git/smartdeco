"""
Pipeline du brouillon IA (section 6), exécuté par un worker Celery :
1. photo déjà réduite à 1536 px / WebP à l'upload
2. analyse + segmentation
3. palette selon le style et les couleurs existantes
4. recoloration murs + sol
5. recherche de produits sous contraintes de budget et de dimensions
6. rédaction de la note de présentation
7. contrôle automatique, enregistrement de la version, notification
"""

from __future__ import annotations

import json
import math

from django.core.cache import cache
from django.db import transaction
from django.db.models import Max

from smartdeco.ai import llm
from smartdeco.ai import services as ai
from smartdeco.catalog.services import recommend
from smartdeco.core import mail
from smartdeco.core.domain import check_proposal, color_name_to_hex
from smartdeco.core.runtime import get_ai_settings

from .models import GenerationJob, Image, Project


def run_draft(job: GenerationJob, progress) -> dict:
    from smartdeco.proposals.models import Proposal, ProposalItem

    project = Project.objects.select_related("user").get(pk=job.project_id)
    original = project.images.filter(type=Image.Type.ORIGINAL).order_by("-version").first()
    cache_key = f"draft:{job.cache_key}" if job.cache_key else None
    result = cache.get(cache_key) if cache_key else None

    if not result:
        analysis, masks = None, []
        if original:
            progress(10, "Analyse de la photo")
            analysis = ai.analyze(original.file)
            masks = [{"label": m["label"], "key": m["key"]} for m in ai.segment(original.file)["masks"]]

        progress(30, "Construction de la palette")
        style = project.style or (project.user.preferred_styles or [None])[0] or (analysis or {}).get("current_style") or "contemporain"
        liked = [h for h in (color_name_to_hex(c) for c in [*project.liked_colors, *project.user.favorite_colors]) if h]
        avoid = [h for h in (color_name_to_hex(c) for c in project.avoid_colors) if h]
        palette = ai.palette(style, (analysis or {}).get("dominant_colors", []), liked, avoid)["colors"]

        recolored = None
        if original and masks:
            progress(45, "Recoloration des murs et du sol")
            wall = next((m for m in masks if m["label"] == "wall"), None)
            floor = next((m for m in masks if m["label"] == "floor"), None)
            targets = []
            if wall:
                targets.append((wall["key"], next((c["hex"] for c in palette if c.get("role") == "wall"), palette[0]["hex"])))
            if floor:
                targets.append((floor["key"], next((c["hex"] for c in palette if c.get("role") == "floor"), palette[-1]["hex"])))
            if targets:
                out = ai.recolor(original.file, f"projects/{project.id}/recolored/{job.id}.webp", targets)
                recolored = {"key": out["output_key"], "width": out["width"], "height": out["height"]}

        progress(65, "Recherche de produits dans le catalogue")
        room = project.room_type or (analysis or {}).get("room_type") or "salon"
        surface = project.surface or (analysis or {}).get("estimated_surface_m2")
        max_side = round(math.sqrt(surface * 10_000) * 0.9) if surface else None
        products = recommend(
            text=f"{room} style {style}. {project.wishes}. Couleurs : {', '.join(c.get('name') or c['hex'] for c in palette)}",
            budget=project.budget,
            style_name=style,
            color_hexes=[c["hex"] for c in palette],
            avoid_colors=project.avoid_colors,
            max_width_cm=max_side,
            max_depth_cm=max_side,
        )

        progress(80, "Rédaction de la note de présentation")
        note = write_note(project.name, room, style, project.budget, palette, products, project.keep_furniture)
        result = {"analysis": analysis, "palette": palette, "recolored": recolored, "masks": masks, "products": products, "note": note}
        if cache_key:
            cache.set(cache_key, result, 7 * 24 * 3600)

    progress(90, "Contrôle et enregistrement")
    analysis = result["analysis"] or {}
    checks = check_proposal(
        project.budget,
        project.surface or analysis.get("estimated_surface_m2"),
        [
            {"name": p["name"], "price": p["price"], "quantity": 1, "width_cm": p["width_cm"], "depth_cm": p["depth_cm"]}
            for p in result["products"]
        ],
    )

    with transaction.atomic():
        image = None
        if result["recolored"]:
            image = Image.objects.create(
                project=project,
                type=Image.Type.RECOLORED,
                file=result["recolored"]["key"],
                version=project.images.filter(type=Image.Type.RECOLORED).count() + 1,
                parent=original,
                width=result["recolored"]["width"],
                height=result["recolored"]["height"],
                quality_score=analysis.get("quality_score"),
                meta={"masks": result["masks"], "palette": result["palette"]},
            )
        if original:
            original.meta = {**original.meta, "masks": result["masks"]}
            original.save(update_fields=["meta"])
        version = (project.proposals.aggregate(v=Max("version"))["v"] or 0) + 1
        proposal = Proposal.objects.create(
            project=project,
            version=version,
            status=Proposal.Status.AI_DRAFT,
            note=result["note"],
            palette={"colors": result["palette"]},
            image=image,
            estimated_budget=checks["total"],
            checks=checks,
        )
        ProposalItem.objects.bulk_create([ProposalItem(proposal=proposal, product_id=p["id"], quantity=1) for p in result["products"]])
        project.status = (
            Project.Status.IN_REVIEW if project.mode == Project.Mode.WITH_ARCHITECT and project.architect_id else Project.Status.DRAFT_READY
        )
        project.palette = {"colors": result["palette"]}
        if result["analysis"]:
            project.analysis = result["analysis"]
        project.room_type = project.room_type or analysis.get("room_type") or ""
        project.surface = project.surface or analysis.get("estimated_surface_m2")
        project.save()

    mail.draft_ready(project.user.email, project.id, project.name)
    return {"products": len(result["products"]), "total": checks["total"], "checks": checks}


def write_note(name, room, style, budget, palette, products, keep) -> str:
    total = sum(p["price"] for p in products)
    fallback = (
        f"Proposition « {name} » : un {room} au style {style}. "
        f"Palette : {', '.join(c.get('name') or c['hex'] for c in palette)}. "
        f"{len(products)} produits sélectionnés pour {total} DT sur un budget de {budget} DT"
        + (f", en conservant : {', '.join(keep)}." if keep else ".")
    )
    try:
        res = llm.chat(
            model=get_ai_settings()["llm_model"],
            temperature=0.5,
            max_tokens=1500,
            messages=[
                {
                    "role": "system",
                    "content": "Tu es décorateur d'intérieur. Rédige une note de présentation de 80 à 120 mots, en français, chaleureuse et concrète. Cite uniquement les produits fournis, avec leur nom exact. N'invente aucun prix ni produit.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "piece": room,
                            "style": style,
                            "budget": budget,
                            "total": total,
                            "palette": [{"hex": c["hex"], "nom": c.get("name"), "role": c.get("role")} for c in palette],
                            "produits": [{"nom": p["name"], "prix": p["price"], "categorie": p["category"]} for p in products],
                            "meubles_conserves": keep,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        )
        return (res["content"] or "").strip() or fallback
    except Exception:  # noqa: BLE001 — la note par défaut suffit si le modèle est indisponible
        return fallback
