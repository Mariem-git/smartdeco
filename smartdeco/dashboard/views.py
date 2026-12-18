"""Espace administrateur (section 4.6) : tableau de bord, catalogue, comptes, architectes, indicateurs, paramètres IA."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from smartdeco.accounts import services as accounts
from smartdeco.accounts.models import ArchitectProfile, User
from smartdeco.catalog import services as catalog
from smartdeco.catalog.models import Category, Product, Style
from smartdeco.core.errors import BadRequest
from smartdeco.core.runtime import get_ai_settings, update_ai_settings
from smartdeco.core.views import role_required
from smartdeco.projects.models import GenerationJob

from . import services

admin_only = role_required("ADMIN")


@admin_only
def dashboard(request):
    days = int(request.GET.get("jours", 30))
    s = services.stats(request.user, days)
    peak = max([d["count"] for d in s["drafts_per_day"]] or [1])
    for d in s["drafts_per_day"]:
        d["pct"] = round(d["count"] / peak * 100)
    return render(
        request, "gestion/dashboard.html", {"s": s, "days": days, "recent_failures": GenerationJob.objects.filter(status="FAILED")[:5]}
    )


@admin_only
def indicators(request):
    days = int(request.GET.get("jours", 90))
    return render(request, "gestion/indicators.html", {"ind": services.indicators(days), "days": days})


@admin_only
def products(request):
    qs = Product.objects.select_related("category").order_by("-updated_at")
    q = request.GET.get("q", "")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(supplier__icontains=q))
    if request.GET.get("categorie"):
        qs = qs.filter(category_id=request.GET["categorie"])
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "gestion/products.html",
        {
            "page": page,
            "q": q,
            "categories": Category.objects.all(),
            "styles": Style.objects.all(),
            "missing_embeddings": Product.objects.filter(embedding__isnull=True).count(),
            "csv_columns": catalog.CSV_COLUMNS,
        },
    )


def _product_from_post(post):
    def num(k):
        v = (post.get(k) or "").strip()
        if not v:
            return None
        if not v.isdigit():
            raise BadRequest(_("Valeur numérique invalide"))
        return int(v)

    if not post.get("name") or num("price") is None:
        raise BadRequest(_("Nom et prix obligatoires"))
    return {
        "name": post["name"].strip()[:160],
        "description": post.get("description", ""),
        "price": num("price"),
        "width_cm": num("width_cm"),
        "depth_cm": num("depth_cm"),
        "height_cm": num("height_cm"),
        "material": post.get("material", "")[:60],
        "color": post.get("color", "")[:40],
        "color_hex": (post.get("color_hex") or "").upper()[:7],
        "stock": num("stock") or 0,
        "supplier": post.get("supplier", "")[:120],
        "buy_url": post.get("buy_url", "").strip(),
        "images": [u.strip() for u in post.get("images", "").splitlines() if u.strip().startswith(("http://", "https://"))],
        "category": get_object_or_404(Category, pk=post.get("category")),
        "active": bool(post.get("active")),
    }


@admin_only
def product_edit(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    if request.method == "POST":
        p = catalog.save_product(_product_from_post(request.POST), [int(x) for x in request.POST.getlist("styles")], product)
        messages.success(request, _("Produit enregistré."))
        return redirect("gestion:product_edit", pk=p.pk)
    return render(
        request,
        "gestion/product_form.html",
        {
            "p": product,
            "categories": Category.objects.all(),
            "styles": Style.objects.all(),
            "selected": set(product.styles.values_list("id", flat=True)) if product else set(),
        },
    )


@admin_only
@require_POST
def product_import(request):
    f = request.FILES.get("file")
    if not f:
        messages.error(request, _("Choisissez un fichier CSV."))
    else:
        r = catalog.import_csv(f.read().decode("utf-8", errors="replace"))
        messages.success(
            request,
            _("Import terminé : %(c)s créés, %(u)s mis à jour, %(e)s erreurs.")
            % {"c": r["created"], "u": r["updated"], "e": len(r["errors"])},
        )
        for err in r["errors"][:10]:
            messages.warning(request, _("Ligne %(l)s : %(m)s") % {"l": err["line"], "m": err["message"]})
    return redirect("gestion:products")


@admin_only
@require_POST
def taxonomy(request):
    kind, name = request.POST.get("kind"), (request.POST.get("name") or "").strip()[:60]
    if name:
        if kind == "category":
            Category.objects.get_or_create(name=name)
        elif kind == "style":
            Style.objects.get_or_create(name=name, defaults={"keywords": [name.lower()]})
        messages.success(request, _("Ajouté : %(n)s") % {"n": name})
    return redirect("gestion:products")


@admin_only
@require_POST
def embeddings(request):
    from smartdeco.catalog.tasks import embed_missing

    embed_missing.delay()
    messages.success(request, _("Calcul des embeddings lancé en arrière-plan."))
    return redirect("gestion:products")


@admin_only
def users(request):
    qs = User.objects.order_by("-date_joined")
    q = request.GET.get("q", "")
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(name__icontains=q))
    if request.GET.get("role"):
        qs = qs.filter(role=request.GET["role"])
    if request.method == "POST":
        accounts.admin_set_user(
            request.user, request.POST.get("user_id"), request.POST.get("status") or None, request.POST.get("role") or None
        )
        messages.success(request, _("Compte mis à jour."))
        return redirect(request.get_full_path())
    return render(
        request,
        "gestion/users.html",
        {"page": Paginator(qs, 30).get_page(request.GET.get("page")), "q": q, "roles": User.Role.choices, "statuses": User.Status.choices},
    )


@admin_only
def architects(request):
    if request.method == "POST":
        field = request.POST.get("field")
        value = request.POST.get("value") == "1"
        accounts.admin_set_architect(
            request.user, request.POST.get("user_id"), value if field == "validated" else None, value if field == "active" else None
        )
        messages.success(request, _("Architecte mis à jour."))
        return redirect("gestion:architects")
    return render(
        request,
        "gestion/architects.html",
        {"architects": ArchitectProfile.objects.select_related("user").order_by("validated", "-created_at")},
    )


@admin_only
def ai_settings(request):
    if request.method == "POST":
        update_ai_settings(
            {
                "llm_model": request.POST.get("llm_model", "").strip() or get_ai_settings()["llm_model"],
                "drafts_per_day": request.POST.get("drafts_per_day", 10),
                "agent_messages_per_day": request.POST.get("agent_messages_per_day", 60),
                "visitor_messages_per_day": request.POST.get("visitor_messages_per_day", 8),
                "render_enabled": bool(request.POST.get("render_enabled")),
                "agent_system_prompt": request.POST.get("agent_system_prompt", ""),
            }
        )
        messages.success(request, _("Paramètres enregistrés."))
        return redirect("gestion:settings")
    return render(request, "gestion/settings.html", {"s": get_ai_settings(), "jobs": GenerationJob.objects.select_related("project")[:20]})
