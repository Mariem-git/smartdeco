"""Architectes et propositions : attribution, révision, contrôle, envoi, réponse du client."""

from __future__ import annotations

import re

from django.db import transaction
from django.db.models import Count, Q
from django.utils.translation import gettext as _

from smartdeco.accounts.models import ArchitectProfile, User
from smartdeco.catalog.models import Product
from smartdeco.core import mail
from smartdeco.core.access import load_project, load_proposal_for_architect
from smartdeco.core.domain import can_transition, check_proposal
from smartdeco.core.errors import BadRequest, Conflict, Forbidden, NotFound
from smartdeco.projects.models import Project

from .models import Proposal, ProposalComment, ProposalItem, ShoppingItem


def list_architects(city: str = "", specialty: str = ""):
    qs = ArchitectProfile.objects.select_related("user").filter(
        validated=True, active=True, available=True, user__status=User.Status.ACTIVE
    )
    if city:
        qs = qs.filter(city__iexact=city)
    if specialty:
        qs = qs.filter(specialties__contains=[specialty])
    return qs.order_by("created_at")


def auto_assign(project: Project):
    """Architecte validé et disponible, dont la spécialité correspond au type de pièce ou au style, le moins chargé."""
    candidates = list(list_architects())
    if not candidates:
        return None
    loads = dict(
        Project.objects.filter(
            architect_id__in=[c.user_id for c in candidates], status__in=["IN_REVIEW", "PROPOSAL_SENT"], deleted_at__isnull=True
        )
        .values_list("architect_id")
        .annotate(n=Count("id"))
    )
    wanted = {s.lower() for s in (project.room_type, project.style) if s}
    candidates.sort(key=lambda c: (-int(any(s.lower() in wanted for s in c.specialties)), loads.get(c.user_id, 0)))
    return candidates[0].user_id


def _copy_version(src: Proposal, architect_id, status=Proposal.Status.IN_REVIEW) -> Proposal:
    new = Proposal.objects.create(
        project_id=src.project_id,
        architect_id=architect_id,
        version=src.version + 1,
        status=status,
        note=src.note,
        palette=src.palette,
        image_id=src.image_id,
        estimated_budget=src.estimated_budget,
        checks=src.checks,
    )
    ProposalItem.objects.bulk_create(
        [ProposalItem(proposal=new, product_id=i.product_id, quantity=i.quantity, comment=i.comment) for i in src.items.all()]
    )
    return new


def request_architect(user, project_id, architect_id=None) -> Project:
    """Passe le projet en mode « Avec un architecte » et ouvre une nouvelle version en révision."""
    project = load_project(user, project_id, "write")
    if project.architect_id and project.mode == Project.Mode.WITH_ARCHITECT:
        return project
    if architect_id:
        if not list_architects().filter(user_id=architect_id).exists():
            raise BadRequest(_("Cet architecte n'est pas disponible"))
        chosen = int(architect_id)
    else:
        chosen = auto_assign(project)
        if not chosen:
            raise Conflict(_("Aucun architecte disponible pour le moment. Le mode « Brouillon IA seul » reste disponible."))
    with transaction.atomic():
        draft = project.proposals.order_by("-version").first()
        if draft and draft.status == Proposal.Status.AI_DRAFT:
            _copy_version(draft, chosen)
        project.architect_id, project.mode, project.status = chosen, Project.Mode.WITH_ARCHITECT, Project.Status.IN_REVIEW
        project.save()
    architect = User.objects.filter(pk=chosen).first()
    if architect:
        mail.architect_assigned(architect.email, project.name)
    return project


def architect_projects(user):
    if not user.is_architect:
        raise Forbidden(_("Réservé aux architectes"))
    return (
        Project.objects.filter(architect=user, deleted_at__isnull=True)
        .select_related("user")
        .prefetch_related("images", "proposals")
        .order_by("-updated_at")
    )


def get_proposal(user, proposal_id) -> Proposal:
    proposal = Proposal.objects.select_related("project").filter(pk=proposal_id).first()
    if not proposal:
        raise NotFound(_("Proposition introuvable"))
    load_project(user, proposal.project_id, "read")
    return proposal


def compute_checks(proposal: Proposal) -> dict:
    items = proposal.items.select_related("product")
    return check_proposal(
        proposal.project.budget,
        proposal.project.surface,
        [
            {
                "name": i.product.name,
                "price": i.product.price,
                "quantity": i.quantity,
                "width_cm": i.product.width_cm,
                "depth_cm": i.product.depth_cm,
            }
            for i in items
        ],
    )


def update_proposal(user, proposal_id, note=None, palette=None, style=None, items=None, image_id=None) -> Proposal:
    """L'architecte modifie palette, produits, quantités et notes. Seule une proposition en révision est modifiable."""
    proposal = load_proposal_for_architect(user, proposal_id)
    if proposal.status != Proposal.Status.IN_REVIEW:
        raise Conflict(_("Seule une proposition en cours de révision est modifiable"))
    if items is not None:
        clean = []
        for it in items:
            try:
                pid, qty = int(it["product_id"]), int(it.get("quantity", 1))
            except (KeyError, TypeError, ValueError) as exc:
                raise BadRequest(_("Ligne de proposition invalide")) from exc
            if not 1 <= qty <= 99:
                raise BadRequest(_("Quantité entre 1 et 99"))
            clean.append((pid, qty, (it.get("comment") or "")[:500]))
        ids = {c[0] for c in clean}
        if Product.objects.filter(id__in=ids, active=True).count() != len(ids):
            raise BadRequest(_("Produit inconnu ou désactivé dans la proposition"))
    with transaction.atomic():
        if note is not None:
            proposal.note = note[:5000]
        if palette is not None:
            colors = palette.get("colors") if isinstance(palette, dict) else None
            if not isinstance(colors, list) or not all(
                isinstance(c, dict) and re.match(r"^#[0-9A-Fa-f]{6}$", str(c.get("hex", ""))) for c in colors
            ):
                raise BadRequest(_("Palette invalide"))
            proposal.palette = {"colors": [{k: c[k] for k in ("hex", "role", "name") if c.get(k)} for c in colors][:8]}
        if image_id:
            from smartdeco.projects.models import Image

            image = Image.objects.filter(pk=image_id, project_id=proposal.project_id).first()
            if not image:
                raise BadRequest(_("Image inconnue"))
            proposal.image = image
        if style:
            Project.objects.filter(pk=proposal.project_id).update(style=style)
        if items is not None:
            proposal.items.all().delete()
            ProposalItem.objects.bulk_create([ProposalItem(proposal=proposal, product_id=p, quantity=q, comment=c) for p, q, c in clean])
        proposal.save()
        checks = compute_checks(proposal)
        proposal.checks, proposal.estimated_budget = checks, checks["total"]
        proposal.save(update_fields=["checks", "estimated_budget", "updated_at"])
    return proposal


def send_proposal(user, proposal_id) -> Proposal:
    """Envoi au client après contrôle automatique (budget, dimensions)."""
    proposal = load_proposal_for_architect(user, proposal_id)
    if not can_transition(proposal.status, Proposal.Status.SENT):
        raise Conflict(_("Cette proposition ne peut pas être envoyée"))
    checks = compute_checks(proposal)
    if not checks["ok"]:
        raise BadRequest(_("Le contrôle automatique a bloqué l'envoi"), checks)
    with transaction.atomic():
        proposal.status, proposal.checks, proposal.estimated_budget = Proposal.Status.SENT, checks, checks["total"]
        proposal.save()
        Project.objects.filter(pk=proposal.project_id).update(status=Project.Status.PROPOSAL_SENT)
    mail.proposal_sent(proposal.project.user.email, proposal.project_id, proposal.project.name)
    return proposal


def respond(user, proposal_id, decision: str, comment: str = "") -> Proposal:
    """Réponse du client : accepter, demander une modification (nouvelle version) ou refuser."""
    proposal = Proposal.objects.select_related("project").filter(pk=proposal_id).first()
    if not proposal:
        raise NotFound(_("Proposition introuvable"))
    if not user.is_client or proposal.project.user_id != user.id:
        raise Forbidden(_("Accès refusé"))
    target = {"accept": "ACCEPTED", "reject": "REJECTED", "changes": "CHANGES_REQUESTED"}.get(decision)
    if not target:
        raise BadRequest(_("Décision inconnue"))
    if not can_transition(proposal.status, target):
        raise Conflict(_("Cette proposition n'attend pas de réponse"))
    if proposal.status == Proposal.Status.AI_DRAFT and target == "CHANGES_REQUESTED":
        raise Conflict(_("Demandez un architecte pour modifier un brouillon IA"))
    if target == "CHANGES_REQUESTED" and not comment.strip():
        raise BadRequest(_("Expliquez la modification souhaitée"))
    project = proposal.project
    with transaction.atomic():
        proposal.status = target
        proposal.save(update_fields=["status", "updated_at"])
        if comment.strip():
            ProposalComment.objects.create(proposal=proposal, author=user, content=comment.strip()[:2000])
        if target == "ACCEPTED":
            # La proposition acceptée devient la liste d'achat figée.
            ShoppingItem.objects.filter(project=project).delete()
            merged: dict[int, int] = {}
            for i in proposal.items.all():
                merged[i.product_id] = merged.get(i.product_id, 0) + i.quantity
            ShoppingItem.objects.bulk_create(
                [ShoppingItem(project=project, product_id=p, quantity=q, frozen=True) for p, q in merged.items()]
            )
            project.status = Project.Status.ACCEPTED
        elif target == "REJECTED":
            project.status = Project.Status.REJECTED
        else:
            _copy_version(proposal, proposal.architect_id)
            project.status = Project.Status.IN_REVIEW
        project.save(update_fields=["status", "updated_at"])
    if proposal.architect_id:
        label = {"ACCEPTED": "acceptée", "REJECTED": "refusée", "CHANGES_REQUESTED": "modification demandée"}[target]
        mail.client_responded(proposal.architect.email, project.name, label)
    return proposal


def add_comment(user, proposal_id, content: str) -> ProposalComment:
    proposal = get_proposal(user, proposal_id)
    if user.is_admin:
        raise Forbidden(_("L'administrateur a un accès en lecture seule"))
    if not content.strip():
        raise BadRequest(_("Commentaire vide"))
    return ProposalComment.objects.create(proposal=proposal, author=user, content=content.strip()[:2000])


def delete_unsent(user, proposal_id):
    proposal = load_proposal_for_architect(user, proposal_id)
    if proposal.status != Proposal.Status.IN_REVIEW:
        raise Conflict(_("Seul un brouillon non envoyé peut être supprimé"))
    proposal.delete()


def architect_stats(user) -> dict:
    by_status = dict(Project.objects.filter(architect=user, deleted_at__isnull=True).values_list("status").annotate(n=Count("id")))
    sent = Proposal.objects.filter(architect=user, status__in=["SENT", "ACCEPTED", "REJECTED", "CHANGES_REQUESTED"]).count()
    accepted = Proposal.objects.filter(architect=user, status="ACCEPTED").count()
    return {
        "projects_by_status": by_status,
        "proposals_sent": sent,
        "acceptance_rate": round(accepted / sent * 100) if sent else None,
        "to_review": Proposal.objects.filter(Q(architect=user) & Q(status="IN_REVIEW")).count(),
    }
