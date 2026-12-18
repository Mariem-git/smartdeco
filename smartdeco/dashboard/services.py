"""Tableau de bord admin (4.6), indicateurs (5.7, 11.2, 12.2), export PDF et lien de partage."""

from __future__ import annotations

import io
import json
from datetime import timedelta

from django.core import signing
from django.core.files.storage import default_storage
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDay
from django.utils import timezone
from django.utils.translation import gettext as _

from smartdeco.accounts.models import User
from smartdeco.agent.models import Conversation, Message
from smartdeco.core.access import load_project
from smartdeco.core.domain import citation_validity, mean, meets_target, percentile, ratio
from smartdeco.core.errors import BadRequest, Forbidden, NotFound
from smartdeco.projects.models import GenerationJob, Image, Project
from smartdeco.proposals.models import Proposal, ProposalItem


def stats(user, days: int = 30) -> dict:
    if not user.is_admin:
        raise Forbidden(_("Réservé à l'administrateur"))
    since = timezone.now() - timedelta(days=days)
    jobs = GenerationJob.objects.filter(created_at__gte=since)
    total_jobs = jobs.count()
    failed = jobs.filter(status="FAILED").count()
    avg = jobs.filter(type="DRAFT", status="DONE").aggregate(a=Avg("duration_ms"))["a"]
    thumbs = dict(Image.objects.filter(thumb__isnull=False).values_list("thumb").annotate(n=Count("id")))
    up, down = thumbs.get(1, 0), thumbs.get(-1, 0)
    with_prop = Project.objects.filter(created_at__gte=since, proposals__isnull=False).distinct().count()
    accepted = Project.objects.filter(created_at__gte=since, status="ACCEPTED").count()
    per_day = jobs.filter(type="DRAFT").annotate(day=TruncDay("created_at")).values("day").annotate(count=Count("id")).order_by("day")
    return {
        "period_days": days,
        "users": dict(User.objects.values_list("role").annotate(n=Count("id"))),
        "active_users": User.objects.filter(Q(projects__updated_at__gte=since) | Q(conversations__created_at__gte=since))
        .distinct()
        .count(),
        "drafts_per_day": [{"day": r["day"].date().isoformat(), "count": r["count"]} for r in per_day],
        "avg_draft_seconds": round(avg / 1000, 1) if avg else None,
        "failure_rate": round(failed / total_jobs * 100, 1) if total_jobs else 0,
        "top_styles": list(
            Project.objects.filter(created_at__gte=since)
            .exclude(style="")
            .values("style")
            .annotate(count=Count("id"))
            .order_by("-count")[:8]
        ),
        "satisfaction": {"up": up, "down": down, "rate": round(up / (up + down) * 100) if up + down else None},
        "top_products": list(
            ProposalItem.objects.filter(proposal__created_at__gte=since)
            .values("product_id", "product__name")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        ),
        "conversion_rate": round(accepted / with_prop * 100) if with_prop else None,
        "projects_from_agent": Conversation.objects.filter(created_at__gte=since, project__isnull=False).count(),
    }


def read_eval(name: str):
    """Résultats des scripts d'évaluation hors ligne (voir docs/EVALUATION.md), s'ils ont été lancés."""
    try:
        with default_storage.open(f"eval/{name}", "rb") as f:
            return json.loads(f.read().decode())
    except Exception:  # noqa: BLE001
        return None


def _ind(key, label, value, unit, target, sample, source):
    return {
        "key": key,
        "label": label,
        "value": value,
        "unit": unit,
        "target": target,
        "sample": sample,
        "source": source,
        "met": meets_target(value, target),
    }


def indicators(days: int = 90) -> dict:
    since = timezone.now() - timedelta(days=days)
    convs = Conversation.objects.filter(created_at__gte=since, user__isnull=False)
    created = [c.state or {} for c in convs.filter(status="PROJECT_CREATED", project__isnull=False)]
    ratings = [s["rating"] for s in (c.state or {} for c in convs) if isinstance(s.get("rating"), int)]
    cit = citation_validity(
        [
            {"cited": len((m or {}).get("cited", [])), "rejected": (m or {}).get("rejected_citations", 0)}
            for m in Message.objects.filter(role="AGENT", created_at__gte=since).exclude(content="").values_list("tool_call", flat=True)
        ]
    )
    drafts = list(Proposal.objects.filter(status="AI_DRAFT", created_at__gte=since).values_list("estimated_budget", "project__budget"))
    budget_ok = sum(1 for est, b in drafts if est <= b)

    agent = [
        _ind(
            "agent_no_correction",
            "Projets créés par l'agent sans correction manuelle",
            ratio(sum(1 for s in created if not s.get("manual_correction")), len(created)),
            "%",
            (">=", 80),
            len(created),
            "conversations",
        ),
        _ind(
            "agent_questions",
            "Nombre moyen de questions posées",
            mean(s.get("questions_asked", 0) for s in created),
            "",
            ("<=", 3),
            len(created),
            "conversations",
        ),
        _ind(
            "agent_citations",
            "Produits cités qui existent dans le catalogue (avant contrôle)",
            cit["rate"],
            "%",
            (">=", 100),
            cit["sample"],
            "messages de l'agent",
        ),
        _ind(
            "agent_budget",
            "Budget respecté dans les recommandations",
            ratio(budget_ok, len(drafts)),
            "%",
            (">=", 100),
            len(drafts),
            "brouillons IA",
        ),
        _ind(
            "agent_satisfaction",
            "Satisfaction des clients sur la conversation",
            mean(ratings),
            "/5",
            (">=", 4),
            len(ratings),
            "notes des clients",
        ),
    ]

    jobs = GenerationJob.objects.filter(created_at__gte=since)
    durations = [
        d / 1000 for d in jobs.filter(type="DRAFT", status="DONE", duration_ms__isnull=False).values_list("duration_ms", flat=True)
    ]
    finished = list(jobs.filter(status__in=["DONE", "FAILED"]).values_list("status", flat=True))
    thumbs = list(Image.objects.filter(thumb__isnull=False, created_at__gte=since).values_list("thumb", "project__mode"))
    decided = list(
        Proposal.objects.filter(
            created_at__gte=since, status__in=["ACCEPTED", "REJECTED", "CHANGES_REQUESTED"], architect__isnull=False
        ).values_list("status", flat=True)
    )
    retrieval = read_eval("retrieval.json")
    clip = next((m for m in (retrieval or {}).get("models", []) if "clip" in m["model"].lower()), None)
    success = [
        _ind(
            "draft_time_p95",
            "Temps d'un brouillon complet (95e centile)",
            percentile(durations, 95),
            "s",
            ("<", 60),
            len(durations),
            "tâches de génération",
        ),
        _ind("draft_time_avg", "Temps moyen d'un brouillon", mean(durations), "s", ("<", 60), len(durations), "tâches de génération"),
        _ind(
            "thumbs_up",
            "Brouillons notés positivement",
            ratio(sum(1 for t, _ in thumbs if t == 1), len(thumbs)),
            "%",
            (">=", 70),
            len(thumbs),
            "pouces des clients",
        ),
        _ind(
            "reco_precision",
            "Précision de la recommandation (top 5 pertinent)",
            round(clip["precision_at_5"] * 100, 1) if clip else None,
            "%",
            (">=", 80),
            (retrieval or {}).get("dataset", {}).get("queries", 0),
            f"jeu de test du {retrieval['date'][:10]}" if retrieval else "commande eval_retrieval non lancée",
        ),
        {**agent[0], "key": "agent_no_correction_2", "label": "Projets créés par l'agent sans correction"},
        _ind(
            "acceptance",
            "Propositions acceptées par les clients",
            ratio(decided.count("ACCEPTED"), len(decided)),
            "%",
            (">=", 50),
            len(decided),
            "réponses des clients",
        ),
        _ind(
            "failure_rate",
            "Taux d'échec des tâches IA",
            ratio(finished.count("FAILED"), len(finished)),
            "%",
            ("<", 5),
            len(finished),
            "tâches de génération",
        ),
    ]

    projects = Project.objects.filter(created_at__gte=since, deleted_at__isnull=True, proposals__isnull=False).distinct()

    def by_mode(mode):
        ps = list(projects.filter(mode=mode).values_list("status", flat=True))
        dec = [s for s in ps if s in ("ACCEPTED", "REJECTED")]
        t = [x for x, m in thumbs if m == mode]
        return {"projects": len(ps), "acceptance_rate": ratio(dec.count("ACCEPTED"), len(dec)), "thumbs_up_rate": ratio(t.count(1), len(t))}

    review = [
        (u - c).total_seconds() / 60
        for c, u in Proposal.objects.filter(
            project__in=projects, architect__isnull=False, status__in=["SENT", "ACCEPTED", "REJECTED", "CHANGES_REQUESTED"]
        ).values_list("created_at", "updated_at")
    ]
    return {
        "period_days": days,
        "agent": agent,
        "success": success,
        "research": {
            "retrieval": retrieval,
            "agent_rag": read_eval("agent.json"),
            "human_in_the_loop": {
                "ai_only": by_mode("AI_ONLY"),
                "with_architect": by_mode("WITH_ARCHITECT"),
                "architect_review_minutes": {"mean": mean(review), "median": percentile(review, 50), "sample": len(review)},
            },
        },
    }


# ---------------------------------------------------------------- partage et PDF

SHARE_SALT = "smartdeco.share"


def create_share_link(user, project_id, days: int | None = None) -> dict:
    load_project(user, project_id, "write")
    if days is not None and not 1 <= int(days) <= 365:
        raise BadRequest(_("Durée entre 1 et 365 jours"))
    token = signing.dumps({"pid": int(project_id), "d": int(days) if days else None}, salt=SHARE_SALT)
    return {"token": token, "path": f"/partage/{token}/", "expires_in_days": days}


def shared_project(token: str) -> Project:
    try:
        data = signing.loads(token, salt=SHARE_SALT)
        if data.get("d"):
            signing.loads(token, salt=SHARE_SALT, max_age=data["d"] * 86400)
    except signing.BadSignature as exc:
        raise NotFound(_("Lien de partage invalide ou expiré")) from exc
    p = Project.objects.filter(pk=data["pid"], deleted_at__isnull=True).first()
    if not p:
        raise NotFound(_("Projet introuvable"))
    return p


def export_data(p: Project) -> dict:
    proposal = p.proposals.select_related("architect", "image").prefetch_related("items__product").order_by("-version").first()
    images = list(p.images.all())
    before = next((i for i in images if i.type == "ORIGINAL"), None)
    after = (proposal.image if proposal and proposal.image else None) or next((i for i in reversed(images) if i.type != "ORIGINAL"), None)
    palette = ((proposal.palette if proposal else None) or p.palette or {}).get("colors", [])
    shop = list(p.shopping_items.select_related("product"))
    src = shop or (list(proposal.items.all()) if proposal else [])
    lines = [
        {"name": i.product.name, "price": i.product.price, "qty": i.quantity, "url": i.product.buy_url, "image": i.product.image}
        for i in src
    ]
    total = sum(x["price"] * x["qty"] for x in lines)
    return {
        "project": p,
        "proposal": proposal,
        "before": before,
        "after": after,
        "palette": palette,
        "lines": lines,
        "total": total,
        "remaining": p.budget - total,
    }


def moodboard_pdf(p: Project) -> bytes:
    """Moodboard PDF : photo avant, palette, rendu, produits avec prix, notes de l'architecte."""
    from PIL import Image as PILImage
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    d = export_data(p)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"SmartDeco — {p.name}")
    W, H = A4
    y = H - 50
    c.setFillColor(HexColor("#6f5236"))
    c.setFont("Helvetica-Bold", 22)
    c.drawString(40, y, "SmartDeco")
    c.setFillColor(HexColor("#333333"))
    c.setFont("Helvetica", 14)
    c.drawString(170, y, f"—  {p.name}"[:60])
    y -= 20
    c.setFont("Helvetica", 10)
    c.setFillColor(HexColor("#777777"))
    c.drawString(40, y, f"{p.room_type or 'Pièce'} · {p.style or 'style libre'} · budget {p.budget} DT")
    y -= 15

    def img(i):
        if not i:
            return None
        try:
            with default_storage.open(i.file, "rb") as f:
                im = PILImage.open(io.BytesIO(f.read())).convert("RGB")
            return ImageReader(im)
        except Exception:  # noqa: BLE001
            return None

    b, a = img(d["before"]), img(d["after"])
    if b or a:
        for reader, label, x in ((b, "Avant", 40), (a, "Après (proposition)", 305)):
            if reader:
                c.drawImage(reader, x, y - 190, width=250, height=190, preserveAspectRatio=True, anchor="sw")
                c.setFont("Helvetica", 9)
                c.setFillColor(HexColor("#555555"))
                c.drawString(x, y - 203, label)
        y -= 225
    if d["palette"]:
        c.setFont("Helvetica-Bold", 13)
        c.setFillColor(HexColor("#333333"))
        c.drawString(40, y, "Palette")
        y -= 42
        for i, col in enumerate(d["palette"][:7]):
            c.setFillColor(HexColor(col["hex"]))
            c.rect(40 + i * 75, y, 60, 34, fill=1, stroke=0)
            c.setFillColor(HexColor("#444444"))
            c.setFont("Helvetica", 8)
            c.drawString(40 + i * 75, y - 11, f"{col.get('name') or ''} {col['hex']}"[:18])
        y -= 30
    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(HexColor("#333333"))
    c.drawString(40, y, "Produits")
    y -= 18
    for line in d["lines"]:
        if y < 80:
            c.showPage()
            y = H - 50
        c.setFont("Helvetica", 10)
        c.setFillColor(HexColor("#222222"))
        c.drawString(40, y, f"{line['qty']} × {line['name']}"[:80])
        c.setFillColor(HexColor("#6f5236"))
        c.drawRightString(W - 40, y, f"{line['price'] * line['qty']} DT")
        y -= 13
        if line["url"]:
            c.setFont("Helvetica", 8)
            c.setFillColor(HexColor("#4a6fa5"))
            c.drawString(48, y, line["url"][:100])
            c.linkURL(line["url"], (48, y - 2, W - 40, y + 8))
            y -= 13
    y -= 8
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(HexColor("#222222"))
    c.drawString(40, y, f"Total : {d['total']} DT   ·   Budget restant : {d['remaining']} DT")
    y -= 26
    pr = d["proposal"]
    if pr and pr.note:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph

        c.setFont("Helvetica-Bold", 13)
        c.drawString(40, y, f"Notes de l'architecte ({pr.architect.name})" if pr.architect else "Note de présentation")
        para = Paragraph(pr.note.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>"), getSampleStyleSheet()["BodyText"])
        _w, h = para.wrap(W - 80, y)
        if y - 10 - h < 40:
            c.showPage()
            y = H - 40
        para.drawOn(c, 40, y - 10 - h)
    c.showPage()
    c.save()
    return buf.getvalue()
