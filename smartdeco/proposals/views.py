from django.shortcuts import render

from smartdeco.catalog.models import Category, Style
from smartdeco.core.access import load_project
from smartdeco.core.views import role_required

from . import services


@role_required("ARCHITECT")
def dashboard(request):
    projects = list(services.architect_projects(request.user))
    groups = {"todo": [], "sent": [], "done": []}
    for p in projects:
        groups["todo" if p.status == "IN_REVIEW" else "sent" if p.status == "PROPOSAL_SENT" else "done"].append(p)
    return render(
        request,
        "architect/dashboard.html",
        {"groups": groups, "stats": services.architect_stats(request.user), "profile": getattr(request.user, "architect_profile", None)},
    )


@role_required("ARCHITECT")
def project(request, pk):
    p = load_project(request.user, pk, "read")
    proposals = list(
        p.proposals.select_related("architect", "image")
        .prefetch_related("items__product__category", "comments__author")
        .order_by("-version")
    )
    current = proposals[0] if proposals else None
    images = list(p.images.all())
    recolored = [i for i in images if i.type != "ORIGINAL"]
    wanted = request.GET.get("image", "")
    after = (
        next((i for i in recolored if str(i.id) == wanted), None)
        or (current.image if current and current.image_id else None)
        or (recolored[-1] if recolored else None)
    )
    return render(
        request,
        "architect/project.html",
        {
            "after": after,
            "p": p,
            "proposals": proposals,
            "current": current,
            "editable": current and current.status == "IN_REVIEW" and current.architect_id == request.user.id,
            "images": images,
            "original": next((i for i in reversed(images) if i.type == "ORIGINAL"), None),
            "recolored": [i for i in images if i.type != "ORIGINAL"],
            "styles": Style.objects.all(),
            "categories": Category.objects.all(),
            "checks": services.compute_checks(current) if current else None,
        },
    )
