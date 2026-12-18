"""Projets : création, liste, corbeille, photos, brouillon IA (file Celery), recoloration, liste d'achat."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.translation import gettext as _

from smartdeco.ai import services as ai
from smartdeco.ai import storage
from smartdeco.core.access import load_project
from smartdeco.core.errors import BadRequest, Conflict, Forbidden, NotFound
from smartdeco.core.runtime import consume_quota, get_ai_settings

from .models import GenerationJob, Image, Project

TRASH_DAYS = 30
PARAM_FIELDS = ["name", "room_type", "budget", "wishes", "style", "surface", "keep_furniture", "liked_colors", "avoid_colors"]
EDITABLE = PARAM_FIELDS + ["archived", "mode", "palette"]


def create_project(user, data: dict) -> Project:
    if not user.is_client:
        raise Forbidden(_("Seuls les clients créent des projets"))
    fields = {k: v for k, v in data.items() if k in PARAM_FIELDS}
    if not fields.get("name") or fields.get("budget") in (None, ""):
        raise BadRequest(_("Nom et budget obligatoires"))
    if int(fields["budget"]) <= 0:
        raise BadRequest(_("Le budget doit être positif"))
    return Project.objects.create(user=user, status=Project.Status.DRAFT_READY, **fields)


def list_projects(user, view: str = "active", q: str = "", status: str = ""):
    qs = Project.objects.select_related("architect", "user").prefetch_related("images")
    if user.is_client:
        qs = qs.filter(user=user)
    elif user.is_architect:
        qs = qs.filter(architect=user)
    if view == "trash":
        qs = qs.filter(deleted_at__isnull=False)
    else:
        qs = qs.filter(deleted_at__isnull=True, archived=(view == "archived"))
    if q:
        qs = qs.filter(name__icontains=q)
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-updated_at")


def update_project(user, project_id, data: dict, source: str = "user") -> Project:
    project = load_project(user, project_id, "write", include_deleted=True)
    restore = data.pop("restore", False)
    regenerate = data.pop("regenerate", False)
    if project.deleted_at and not restore:
        raise BadRequest(_("Projet dans la corbeille : restaurez-le d'abord"))
    if "budget" in data and int(data["budget"]) <= 0:
        raise BadRequest(_("Le budget doit être positif"))
    for k, v in data.items():
        if k in EDITABLE:
            setattr(project, k, v)
    if restore:
        project.deleted_at = None
    if data.get("archived") is True:
        project.status = Project.Status.ARCHIVED
    elif data.get("archived") is False and project.status == Project.Status.ARCHIVED:
        project.status = Project.Status.DRAFT_READY
    project.save()
    if regenerate:
        start_draft(user, project.id)
    if source == "user":
        mark_manual_correction(project.id, data)
    return project


def mark_manual_correction(project_id, data: dict):
    """Indicateur 5.7 : le client corrige lui-même un projet créé par l'agent → la conversation est marquée."""
    from smartdeco.agent.models import Conversation

    if not any(f in data for f in PARAM_FIELDS):
        return
    conv = Conversation.objects.filter(project_id=project_id, status=Conversation.Status.PROJECT_CREATED).first()
    if conv:
        conv.state = {**(conv.state or {}), "manual_correction": True}
        conv.save(update_fields=["state"])


def _delete_files(project: Project):
    for img in project.images.all():
        if not Image.objects.filter(file=img.file).exclude(project=project).exists():
            try:
                storage.default_storage.delete(img.file)
            except Exception:  # noqa: BLE001
                pass


def delete_project(user, project_id, permanent: bool = False):
    """Corbeille de 30 jours, puis suppression définitive."""
    project = load_project(user, project_id, "write", include_deleted=True)
    if permanent or project.deleted_at:
        _delete_files(project)
        project.delete()
        return None
    project.deleted_at = timezone.now()
    project.save(update_fields=["deleted_at", "updated_at"])
    return project


def duplicate_project(user, project_id) -> Project:
    p = load_project(user, project_id, "write")
    with transaction.atomic():
        copy = Project.objects.create(
            user=user,
            name=f"{p.name} (copie)",
            room_type=p.room_type,
            budget=p.budget,
            wishes=p.wishes,
            style=p.style,
            surface=p.surface,
            keep_furniture=p.keep_furniture,
            liked_colors=p.liked_colors,
            avoid_colors=p.avoid_colors,
            status=Project.Status.DRAFT_READY,
        )
        for img in p.images.filter(type=Image.Type.ORIGINAL):
            Image.objects.create(
                project=copy,
                file=img.file,
                type=img.type,
                version=img.version,
                width=img.width,
                height=img.height,
                meta={"hash": img.meta.get("hash")},
            )
    return copy


def purge_trash() -> int:
    old = Project.objects.filter(deleted_at__lt=timezone.now() - timedelta(days=TRASH_DAYS))
    n = 0
    for p in old:
        _delete_files(p)
        p.delete()
        n += 1
    return n


def upload_image(user, project_id, raw: bytes) -> Image:
    project = load_project(user, project_id, "write")
    if not user.photo_consent:
        raise BadRequest(_("Acceptez l'utilisation de vos photos dans votre profil avant de téléverser une image."))
    data, w, h = storage.normalize_upload(raw)
    digest = hashlib.sha256(data).hexdigest()
    key = storage.write_bytes(f"projects/{project.id}/original/{digest[:16]}.webp", data)
    version = project.images.filter(type=Image.Type.ORIGINAL).count() + 1
    return Image.objects.create(
        project=project, file=key, type=Image.Type.ORIGINAL, version=version, width=w, height=h, meta={"hash": digest}
    )


def draft_cache_key(p: Project, image_hash: str | None) -> str:
    payload = json.dumps(
        [image_hash, p.budget, p.style, p.room_type, p.wishes, p.liked_colors, p.avoid_colors, p.keep_furniture], ensure_ascii=False
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def start_draft(user, project_id) -> GenerationJob:
    """Met le brouillon IA en file d'attente (route POST /api/projects/:id/draft et outil generate_draft)."""
    from .tasks import run_job

    project = load_project(user, project_id, "write")
    if project.status in (Project.Status.ACCEPTED, Project.Status.REJECTED):
        raise Conflict(_("Projet clôturé"))
    running = project.jobs.filter(type=GenerationJob.Type.DRAFT, status__in=["QUEUED", "RUNNING"]).first()
    if running:
        return running
    consume_quota("draft", str(user.id), get_ai_settings()["drafts_per_day"])
    last = project.images.filter(type=Image.Type.ORIGINAL).order_by("-version").first()
    job = GenerationJob.objects.create(
        project=project,
        type=GenerationJob.Type.DRAFT,
        cache_key=draft_cache_key(project, last.meta.get("hash") if last else None),
        step="En file d'attente",
    )
    Project.objects.filter(pk=project.pk).update(status=Project.Status.DRAFTING)
    transaction.on_commit(lambda: run_job.delay(job.id))
    return job


def start_render(user, project_id) -> GenerationJob:
    """Rendu complet optionnel (Stable Diffusion + ControlNet), si l'admin l'a activé."""
    from .tasks import run_job

    project = load_project(user, project_id, "write")
    if not get_ai_settings()["render_enabled"]:
        raise BadRequest(_("Le rendu complet n'est pas activé par l'administrateur"))
    if not project.images.filter(type=Image.Type.ORIGINAL).exists():
        raise BadRequest(_("Ajoutez d'abord une photo"))
    consume_quota("draft", str(user.id), get_ai_settings()["drafts_per_day"])
    job = GenerationJob.objects.create(project=project, type=GenerationJob.Type.RENDER, step="En file d'attente")
    transaction.on_commit(lambda: run_job.delay(job.id))
    return job


def get_job(user, job_id) -> GenerationJob:
    job = GenerationJob.objects.filter(pk=job_id).first()
    if not job:
        raise NotFound(_("Tâche introuvable"))
    load_project(user, job.project_id, "read")
    return job


def set_image_feedback(user, image_id, thumb: int, reason: str = "") -> Image:
    image = Image.objects.filter(pk=image_id).first()
    if not image:
        raise NotFound(_("Image introuvable"))
    load_project(user, image.project_id, "write")
    if thumb not in (1, -1):
        raise BadRequest(_("Note invalide"))
    image.thumb, image.feedback_reason = thumb, (reason or "")[:20]
    image.save(update_fields=["thumb", "feedback_reason"])
    return image


def _ensure_masks(source: Image) -> list[dict]:
    masks = source.meta.get("masks") or []
    if not masks:
        masks = [{"label": m["label"], "key": m["key"]} for m in ai.segment(source.file)["masks"]]
        source.meta = {**source.meta, "masks": masks}
        source.save(update_fields=["meta"])
    return masks


def recolor_image(user, image_id, targets: list[dict]) -> Image:
    """Recoloration en un clic d'une zone (murs, sol) à partir des masques déjà calculés."""
    image = Image.objects.select_related("project").filter(pk=image_id).first()
    if not image:
        raise NotFound(_("Image introuvable"))
    project = load_project(user, image.project_id, "read" if user.is_architect else "write")
    source = image if image.type == Image.Type.ORIGINAL else image.parent
    if not source:
        raise BadRequest(_("Image d'origine introuvable"))
    masks = _ensure_masks(source)
    pairs = []
    for t in targets:
        if t.get("zone") not in ("wall", "floor"):
            raise BadRequest(_("Zone inconnue"))
        hex_ = (t.get("hex") or "").upper()
        if not (len(hex_) == 7 and hex_.startswith("#")):
            raise BadRequest(_("Couleur invalide"))
        m = next((m for m in masks if m["label"] == t["zone"]), None)
        if m:
            pairs.append((m["key"], hex_))
    if not pairs:
        raise BadRequest(_("Zone non détectée sur cette photo"))
    version = project.images.filter(type=Image.Type.RECOLORED).count() + 1
    out = ai.recolor(source.file, f"projects/{project.id}/recolored/v{version}-{int(time.time() * 1000)}.webp", pairs)
    return Image.objects.create(
        project=project,
        file=out["output_key"],
        type=Image.Type.RECOLORED,
        version=version,
        parent=source,
        width=out["width"],
        height=out["height"],
        meta={"masks": masks, "targets": targets},
    )


def delete_image(user, image_id):
    image = Image.objects.filter(pk=image_id).first()
    if not image:
        raise NotFound(_("Image introuvable"))
    load_project(user, image.project_id, "write")
    if not Image.objects.filter(file=image.file).exclude(pk=image.pk).exists():
        try:
            storage.default_storage.delete(image.file)
        except Exception:  # noqa: BLE001
            pass
    image.delete()


# ---------------------------------------------------------------- liste d'achat


def shopping_list(user, project_id) -> dict:
    """Quantités, total, budget restant, alternatives moins chères ou plus haut de gamme."""
    from smartdeco.catalog.models import Product
    from smartdeco.proposals.models import ShoppingItem

    project = load_project(user, project_id, "read")
    items = list(ShoppingItem.objects.filter(project=project).select_related("product__category"))
    rows = []
    for it in items:
        base = Product.objects.filter(category_id=it.product.category_id, active=True, stock__gt=0).exclude(pk=it.product_id)
        rows.append(
            {
                "item": it,
                "subtotal": it.subtotal,
                "cheaper": base.filter(price__lt=it.product.price).order_by("-price").first(),
                "premium": base.filter(price__gt=it.product.price).order_by("price").first(),
            }
        )
    total = sum(r["subtotal"] for r in rows)
    return {
        "items": rows,
        "total": total,
        "budget": project.budget,
        "remaining": project.budget - total,
        "frozen": any(i.frozen for i in items),
    }


def add_to_shopping_list(user, project_id, product_id, quantity: int = 1, replace_product_id=None):
    from smartdeco.catalog.models import Product
    from smartdeco.proposals.models import ShoppingItem

    project = load_project(user, project_id, "write")
    product = Product.objects.filter(pk=product_id, active=True).first()
    if not product:
        raise BadRequest(_("Produit indisponible"))
    quantity = max(1, min(99, int(quantity or 1)))
    frozen = ShoppingItem.objects.filter(project=project, frozen=True).exists()
    if frozen and not replace_product_id:
        raise Conflict(_("La liste d'achat est figée ; seul le remplacement par une alternative est possible"))
    with transaction.atomic():
        if replace_product_id:
            old = ShoppingItem.objects.filter(project=project, product_id=replace_product_id).first()
            if not old:
                raise NotFound(_("Produit à remplacer introuvable"))
            qty, was_frozen = old.quantity, old.frozen
            old.delete()
            ShoppingItem.objects.update_or_create(project=project, product=product, defaults={"quantity": qty, "frozen": was_frozen})
        else:
            ShoppingItem.objects.update_or_create(project=project, product=product, defaults={"quantity": quantity})
    return shopping_list(user, project_id)


def remove_from_shopping_list(user, project_id, product_id):
    from smartdeco.proposals.models import ShoppingItem

    project = load_project(user, project_id, "write")
    if ShoppingItem.objects.filter(project=project, frozen=True).exists():
        raise Conflict(_("La liste d'achat est figée"))
    ShoppingItem.objects.filter(project=project, product_id=product_id).delete()
    return shopping_list(user, project_id)


def style_counts(since):
    return list(
        Project.objects.filter(created_at__gte=since).exclude(style="").values("style").annotate(count=Count("id")).order_by("-count")[:8]
    )
