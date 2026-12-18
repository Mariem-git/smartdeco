from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from smartdeco.catalog.models import Style
from smartdeco.core.access import can_access_project, load_project
from smartdeco.core.domain import NAMED_COLORS
from smartdeco.core.runtime import get_ai_settings
from smartdeco.core.views import role_required
from smartdeco.dashboard import services as dashboard
from smartdeco.proposals.services import list_architects

from . import services
from .models import Image, Project

ROOM_TYPES = ["salon", "chambre", "cuisine", "salle de bain", "bureau", "salle à manger", "entrée", "chambre d'enfant"]


def _list(v):
    return [s.strip() for s in (v or "").split(",") if s.strip()]


def project_form_data(post) -> dict:
    data = {k: post.get(k, "").strip() for k in ("name", "room_type", "wishes", "style")}
    data["budget"] = post.get("budget") or None
    data["surface"] = float(post["surface"].replace(",", ".")) if post.get("surface") else None
    for k in ("keep_furniture", "liked_colors", "avoid_colors"):
        data[k] = _list(post.get(k))
    return data


@role_required("CLIENT")
def project_list(request):
    view = request.GET.get("vue", "actifs")
    view_key = {"actifs": "active", "archives": "archived", "corbeille": "trash"}.get(view, "active")
    items = services.list_projects(request.user, view_key, request.GET.get("q", ""), request.GET.get("statut", ""))
    return render(request, "projects/list.html", {"projects": items, "view": view, "statuses": Project.Status.choices})


@role_required("CLIENT")
def project_new(request):
    form = {}
    if request.method == "POST":
        form = request.POST
        project = services.create_project(request.user, project_form_data(request.POST))
        photo = request.FILES.get("photo")
        if photo:
            services.upload_image(request.user, project.id, photo.read())
        if request.POST.get("launch"):
            services.start_draft(request.user, project.id)
        return redirect("projects:detail", pk=project.id)
    return render(request, "projects/new.html", {"form": form, "rooms": ROOM_TYPES, "styles": Style.objects.all(), "colors": NAMED_COLORS})


@login_required
def project_detail(request, pk):
    user = request.user
    project = load_project(user, pk, "read", include_deleted=user.is_client)
    if user.is_architect:
        return redirect("architect:project", pk=pk)
    proposals = list(
        project.proposals.select_related("architect", "image")
        .prefetch_related("items__product__category", "comments__author")
        .order_by("-version")
    )
    images = list(project.images.all())
    shopping = services.shopping_list(user, pk) if project.shopping_items.exists() else None
    running = project.jobs.filter(status__in=["QUEUED", "RUNNING"]).first()
    recolored = [i for i in images if i.type != "ORIGINAL"]
    wanted = request.GET.get("image", "")
    after = next((i for i in recolored if str(i.id) == wanted), None)
    if after is None and proposals and proposals[0].image_id:
        after = next((i for i in recolored if i.id == proposals[0].image_id), None)
    if after is None and recolored:
        after = recolored[-1]
    swatches = [c["hex"] for c in project.palette_colors] + [
        h for h in NAMED_COLORS.values() if h not in [c["hex"] for c in project.palette_colors]
    ][:14]
    return render(
        request,
        "projects/detail.html",
        {
            "after": after,
            "swatches": swatches,
            "render_enabled": get_ai_settings()["render_enabled"],
            "p": project,
            "proposals": proposals,
            "current": proposals[0] if proposals else None,
            "images": images,
            "original": next((i for i in reversed(images) if i.type == "ORIGINAL"), None),
            "recolored": recolored,
            "shopping": shopping,
            "running": running,
            "architects": list_architects() if user.is_client and project.mode == Project.Mode.AI_ONLY else [],
            "rooms": ROOM_TYPES,
            "styles": Style.objects.all(),
            "can_edit": user.is_client and project.user_id == user.id,
            "last_job": project.jobs.first(),
        },
    )


@role_required("CLIENT")
@require_POST
def project_action(request, pk):
    """Actions simples par formulaire : modifier, archiver, corbeille, restaurer, dupliquer, supprimer."""
    action = request.POST.get("action")
    u = request.user
    if action == "update":
        data = project_form_data(request.POST)
        services.update_project(u, pk, data)
        messages.success(request, _("Projet mis à jour."))
    elif action == "archive":
        services.update_project(u, pk, {"archived": True})
        messages.success(request, _("Projet archivé."))
    elif action == "unarchive":
        services.update_project(u, pk, {"archived": False})
    elif action == "trash":
        services.delete_project(u, pk)
        messages.success(request, _("Projet placé dans la corbeille pour 30 jours."))
        return redirect("projects:list")
    elif action == "restore":
        services.update_project(u, pk, {"restore": True})
        messages.success(request, _("Projet restauré."))
    elif action == "delete":
        services.delete_project(u, pk, permanent=True)
        messages.success(request, _("Projet supprimé définitivement."))
        return redirect("projects:list")
    elif action == "duplicate":
        copy = services.duplicate_project(u, pk)
        messages.success(request, _("Projet dupliqué."))
        return redirect("projects:detail", pk=copy.id)
    return redirect("projects:detail", pk=pk)


def _serve(image: Image):
    try:
        f = default_storage.open(image.file, "rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    resp = FileResponse(f, content_type="image/webp")
    resp["Cache-Control"] = "private, max-age=86400"
    return resp


@login_required
def image_file(request, pk):
    """Les photos des clients ne sont jamais publiques : accès vérifié à chaque requête."""
    image = get_object_or_404(Image.objects.select_related("project"), pk=pk)
    if not can_access_project(request.user, image.project, "read"):
        raise Http404
    return _serve(image)


@login_required
def export_pdf(request, pk):
    p = load_project(request.user, pk, "read")
    resp = HttpResponse(dashboard.moodboard_pdf(p), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="smartdeco-{p.id}.pdf"'
    return resp


def share_view(request, token):
    p = dashboard.shared_project(token)
    return render(request, "projects/share.html", {"d": dashboard.export_data(p), "token": token})


def share_image(request, token, pk):
    p = dashboard.shared_project(token)
    return _serve(get_object_or_404(Image, pk=pk, project=p))


def share_pdf(request, token):
    p = dashboard.shared_project(token)
    resp = HttpResponse(dashboard.moodboard_pdf(p), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="smartdeco-{p.id}.pdf"'
    return resp
