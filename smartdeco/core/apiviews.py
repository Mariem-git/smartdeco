"""
API REST (section 9) — Django REST Framework.
Authentification : jeton JWT (en-tête « Authorization: Bearer … ») ou session du site.
Les vues sont minces : toute la logique est dans les services, partagés avec les pages et l'agent.
"""

from __future__ import annotations

import uuid

from django.contrib.auth import authenticate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from smartdeco.accounts import services as accounts
from smartdeco.accounts.models import ArchitectProfile, User
from smartdeco.agent import services as agent
from smartdeco.catalog import services as catalog
from smartdeco.catalog.models import Category, Product, Style
from smartdeco.dashboard import services as dashboard
from smartdeco.projects import services as projects
from smartdeco.projects.models import GenerationJob
from smartdeco.proposals import services as proposals

from . import serialize as S
from .access import load_project
from .errors import BadRequest, Forbidden
from .runtime import get_ai_settings, update_ai_settings


class AuthThrottle(SimpleRateThrottle):
    """Limite les tentatives de connexion et d'inscription par adresse IP."""

    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def me(request):
    return request.user if request.user and request.user.is_authenticated else None


def require_role(request, *roles):
    u = me(request)
    if not u or u.role not in roles:
        raise Forbidden(_("Accès refusé"))
    return u


def page(request, items, serializer):
    try:
        p = max(1, int(request.query_params.get("page", 1)))
        size = max(1, min(100, int(request.query_params.get("page_size", 24))))
    except ValueError as exc:
        raise BadRequest(_("Pagination invalide")) from exc
    items = list(items)
    return {"items": [serializer(x) for x in items[(p - 1) * size : p * size]], "total": len(items), "page": p, "page_size": size}


def tokens(user):
    r = RefreshToken.for_user(user)
    return {"access": str(r.access_token), "refresh": str(r), "user": S.user(user, private=True)}


# ---------------------------------------------------------------- comptes


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def auth_register(request):
    d = request.data
    user = accounts.register(
        d.get("name", ""),
        d.get("email", ""),
        d.get("password", ""),
        d.get("role", "CLIENT"),
        d.get("city", ""),
        bool(d.get("photo_consent")),
        d.get("bio", ""),
        d.get("specialties") or [],
    )
    if user.status == User.Status.ACTIVE:
        return Response(tokens(user), status=201)
    return Response({"user": S.user(user, private=True), "message": "Un e-mail de confirmation vous a été envoyé."}, status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def auth_login(request):
    user = authenticate(request, email=(request.data.get("email") or "").lower(), password=request.data.get("password") or "")
    if user is None:  # compte suspendu : authenticate renvoie None ; on distingue pour le message
        u = User.objects.filter(email=(request.data.get("email") or "").lower()).first()
        if u and u.status == User.Status.SUSPENDED and u.check_password(request.data.get("password") or ""):
            accounts.check_login(u)
    accounts.check_login(user)
    return Response(tokens(user))


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def auth_forgot(request):
    accounts.forgot_password(request.data.get("email", ""))
    return Response({"message": "Si un compte existe, un lien de réinitialisation a été envoyé."})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def auth_reset(request):
    accounts.reset_password(request.data.get("token", ""), request.data.get("password", ""))
    return Response({"message": "Mot de passe modifié."})


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_verify(request):
    return Response(S.user(accounts.verify_email(request.data.get("token", "")), private=True))


@api_view(["GET"])
@permission_classes([AllowAny])
def auth_me(request):
    u = me(request)
    return Response({"user": S.user(u, private=True) if u else None})


@api_view(["GET", "PATCH", "DELETE"])
def user_detail(request, pk):
    u = me(request)
    if request.method == "DELETE":
        accounts.delete_account(u, pk)
        return Response(status=204)
    if u.id != int(pk) and not u.is_admin:
        raise Forbidden(_("Accès refusé"))
    target = get_object_or_404(User, pk=pk)
    if request.method == "PATCH":
        if u.id != target.id:
            raise Forbidden(_("Seul le titulaire modifie son profil"))
        target = accounts.update_profile(target, dict(request.data))
    return Response(S.user(target, private=True))


# ---------------------------------------------------------------- catalogue


@api_view(["GET"])
@permission_classes([AllowAny])
def taxonomy(request):
    return Response(
        {
            "categories": list(Category.objects.values("id", "name")),
            "styles": list(Style.objects.values("id", "name", "keywords", "palette")),
        }
    )


@api_view(["POST"])
def taxonomy_create(request, kind):
    require_role(request, "ADMIN")
    name = (request.data.get("name") or "").strip()
    if not name:
        raise BadRequest(_("Nom obligatoire"))
    if kind == "categories":
        obj, _created = Category.objects.get_or_create(name=name[:60])
    elif kind == "styles":
        obj, _created = Style.objects.get_or_create(
            name=name[:60],
            defaults={"keywords": request.data.get("keywords") or [name.lower()], "palette": request.data.get("palette") or []},
        )
    else:
        raise BadRequest(_("Type inconnu"))
    return Response({"id": obj.id, "name": obj.name}, status=201)


PRODUCT_FIELDS = [
    "name",
    "description",
    "price",
    "width_cm",
    "depth_cm",
    "height_cm",
    "material",
    "color",
    "color_hex",
    "stock",
    "supplier",
    "buy_url",
    "images",
    "active",
]


def _product_data(d, partial):
    data = {k: d[k] for k in PRODUCT_FIELDS if k in d}
    for k in ("price", "width_cm", "depth_cm", "height_cm", "stock"):
        if k in data:
            data[k] = int(data[k]) if data[k] not in (None, "") else None
            if data[k] is not None and data[k] < 0:
                raise BadRequest(f"{k} doit être positif")
    if "category_id" in d:
        data["category"] = get_object_or_404(Category, pk=d["category_id"])
    if not partial and (not data.get("name") or data.get("price") is None or "category" not in data):
        raise BadRequest(_("Nom, prix et catégorie obligatoires"))
    return data


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def products_list(request):
    if request.method == "POST":
        require_role(request, "ADMIN")
        p = catalog.save_product(_product_data(request.data, False), request.data.get("style_ids") or [])
        return Response(S.product(p), status=201)
    u = me(request)
    include_inactive = bool(u and u.is_admin and request.query_params.get("all"))
    return Response(page(request, catalog.search(request.query_params, include_inactive), S.product))


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([AllowAny])
def product_detail(request, pk):
    p = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    if request.method == "GET":
        if not p.active and not (me(request) and me(request).is_admin):
            raise Forbidden(_("Produit indisponible"))
        return Response(S.product(p))
    require_role(request, "ADMIN")
    if request.method == "DELETE":
        p.active = False  # désactivation : les propositions existantes restent lisibles
        p.save(update_fields=["active"])
        return Response(status=204)
    style_ids = request.data.get("style_ids")
    p = catalog.save_product(_product_data(request.data, True), style_ids, p)
    return Response(S.product(p))


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def products_import(request):
    require_role(request, "ADMIN")
    f = request.FILES.get("file")
    content = f.read().decode("utf-8", errors="replace") if f else request.data.get("csv", "")
    return Response(catalog.import_csv(content))


# ---------------------------------------------------------------- projets


@api_view(["GET", "POST"])
def projects_list(request):
    u = me(request)
    if request.method == "POST":
        return Response(S.project(projects.create_project(u, dict(request.data))), status=201)
    q = request.query_params
    return Response(page(request, projects.list_projects(u, q.get("view", "active"), q.get("q", ""), q.get("status", "")), S.project))


@api_view(["GET", "PATCH", "DELETE"])
def project_detail(request, pk):
    u = me(request)
    if request.method == "DELETE":
        projects.delete_project(u, pk, permanent=request.query_params.get("permanent") == "true")
        return Response(status=204)
    if request.method == "PATCH":
        projects.update_project(u, pk, dict(request.data))
    p = load_project(u, pk, "read", include_deleted=u.is_client)
    return Response(S.project(p, detail=True))


@api_view(["POST"])
def project_duplicate(request, pk):
    return Response(S.project(projects.duplicate_project(me(request), pk)), status=201)


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser])
def project_images(request, pk):
    f = request.FILES.get("file")
    if not f:
        raise BadRequest(_("Fichier manquant"))
    return Response(S.image(projects.upload_image(me(request), pk, f.read())), status=201)


@api_view(["POST"])
def project_draft(request, pk):
    return Response(S.job(projects.start_draft(me(request), pk)), status=202)


@api_view(["POST"])
def project_render(request, pk):
    return Response(S.job(projects.start_render(me(request), pk)), status=202)


@api_view(["POST"])
def project_request_architect(request, pk):
    p = proposals.request_architect(me(request), pk, request.data.get("architect_id"))
    return Response(S.project(p))


@api_view(["GET", "POST"])
def project_shopping(request, pk):
    u = me(request)
    if request.method == "POST":
        s = projects.add_to_shopping_list(
            u, pk, request.data.get("product_id"), request.data.get("quantity", 1), request.data.get("replace_product_id")
        )
    else:
        s = projects.shopping_list(u, pk)
    return Response(S.shopping(s))


@api_view(["DELETE"])
def project_shopping_item(request, pk, product_id):
    return Response(S.shopping(projects.remove_from_shopping_list(me(request), pk, product_id)))


@api_view(["POST"])
def project_share(request, pk):
    return Response(dashboard.create_share_link(me(request), pk, request.data.get("days") or None), status=201)


@api_view(["GET"])
def project_export(request, pk):
    p = load_project(me(request), pk, "read")
    resp = HttpResponse(dashboard.moodboard_pdf(p), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="smartdeco-{p.id}.pdf"'
    return resp


@api_view(["GET"])
@permission_classes([AllowAny])
def share(request, token):
    d = dashboard.export_data(dashboard.shared_project(token))
    p = d["project"]
    return Response(
        {
            "name": p.name,
            "room_type": p.room_type,
            "style": p.style,
            "budget": p.budget,
            "palette": d["palette"],
            "before": S.image(d["before"]) if d["before"] else None,
            "after": S.image(d["after"]) if d["after"] else None,
            "note": d["proposal"].note if d["proposal"] else "",
            "items": [{k: v for k, v in x.items()} for x in d["lines"]],
            "total": d["total"],
        }
    )


@api_view(["POST"])
def image_recolor(request, pk):
    targets = request.data.get("targets") or []
    if not isinstance(targets, list) or not targets:
        raise BadRequest(_("Indiquez au moins une zone à recolorer"))
    return Response(S.image(projects.recolor_image(me(request), pk, targets)), status=201)


@api_view(["POST"])
def image_feedback(request, pk):
    return Response(
        S.image(projects.set_image_feedback(me(request), pk, int(request.data.get("thumb", 0)), request.data.get("reason", "")))
    )


@api_view(["DELETE"])
def image_delete(request, pk):
    projects.delete_image(me(request), pk)
    return Response(status=204)


@api_view(["GET"])
def job_detail(request, pk):
    return Response(S.job(projects.get_job(me(request), pk)))


# ---------------------------------------------------------------- architectes et propositions


@api_view(["GET"])
def architects_list(request):
    return Response(
        [S.architect(a) for a in proposals.list_architects(request.query_params.get("city", ""), request.query_params.get("specialty", ""))]
    )


@api_view(["GET"])
def architect_projects(request):
    u = me(request)
    return Response({"projects": [S.project(p) for p in proposals.architect_projects(u)], "stats": proposals.architect_stats(u)})


@api_view(["GET", "PATCH", "DELETE"])
def proposal_detail(request, pk):
    u = me(request)
    if request.method == "DELETE":
        proposals.delete_unsent(u, pk)
        return Response(status=204)
    if request.method == "PATCH":
        d = request.data
        x = proposals.update_proposal(
            u, pk, note=d.get("note"), palette=d.get("palette"), style=d.get("style"), items=d.get("items"), image_id=d.get("image_id")
        )
    else:
        x = proposals.get_proposal(u, pk)
    return Response(S.proposal(x))


@api_view(["POST"])
def proposal_send(request, pk):
    return Response(S.proposal(proposals.send_proposal(me(request), pk)))


@api_view(["POST"])
def proposal_respond(request, pk):
    return Response(S.proposal(proposals.respond(me(request), pk, request.data.get("decision", ""), request.data.get("comment", ""))))


@api_view(["POST"])
def proposal_comment(request, pk):
    c = proposals.add_comment(me(request), pk, request.data.get("content", ""))
    return Response({"id": c.id, "content": c.content}, status=201)


# ---------------------------------------------------------------- agent conseiller


def visitor_id(request):
    if me(request):
        return None
    vid = request.session.get("visitor_id")
    if not vid:
        vid = request.session["visitor_id"] = uuid.uuid4().hex
    return vid


class AgentThrottle(SimpleRateThrottle):
    scope = "agent"

    def get_cache_key(self, request, view):
        ident = str(request.user.pk) if request.user and request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def conversations(request):
    u = me(request)
    if request.method == "POST":
        c = agent.open_conversation(u, visitor_id(request), request.data.get("project_id"))
        return Response({"id": c.id, "status": c.status, "project_id": c.project_id}, status=201)
    if not u:
        return Response({"items": []})
    return Response(
        {
            "items": [
                {
                    **c,
                    "created_at": S.dt(c["created_at"]),
                    "project": {"id": c["project"].id, "name": c["project"].name} if c["project"] else None,
                }
                for c in agent.list_conversations(u)
            ]
        }
    )


@api_view(["GET", "DELETE"])
@permission_classes([AllowAny])
def conversation_detail(request, pk):
    if request.method == "DELETE":
        agent.delete_conversation(me(request), visitor_id(request), pk)
        return Response(status=204)
    h = agent.history(me(request), visitor_id(request), pk)
    c = h["conversation"]
    return Response(
        {
            "id": c.id,
            "status": c.status,
            "project_id": c.project_id,
            "rating": (c.state or {}).get("rating"),
            "questions_asked": (c.state or {}).get("questions_asked", 0),
            "messages": h["messages"],
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@parser_classes([MultiPartParser, FormParser, JSONParser])
@throttle_classes([AgentThrottle])
def conversation_message(request, pk):
    photo = request.FILES.get("photo")
    return Response(
        agent.send_message(me(request), visitor_id(request), pk, request.data.get("content", ""), photo.read() if photo else None)
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AgentThrottle])
def conversation_correct(request, pk, message_id):
    return Response(agent.correct_message(me(request), visitor_id(request), pk, message_id, request.data.get("content", "")))


@api_view(["POST"])
@permission_classes([AllowAny])
def conversation_rating(request, pk):
    return Response(agent.rate_conversation(me(request), visitor_id(request), pk, request.data.get("rating", 0)))


# ---------------------------------------------------------------- administration


@api_view(["GET"])
def admin_stats(request):
    return Response(dashboard.stats(require_role(request, "ADMIN"), int(request.query_params.get("days", 30))))


@api_view(["GET"])
def admin_indicators(request):
    require_role(request, "ADMIN")
    return Response(dashboard.indicators(int(request.query_params.get("days", 90))))


@api_view(["GET"])
def admin_users(request):
    require_role(request, "ADMIN")
    qs = User.objects.order_by("-date_joined")
    if request.query_params.get("q"):
        qs = qs.filter(email__icontains=request.query_params["q"]) | qs.filter(name__icontains=request.query_params["q"])
    if request.query_params.get("role"):
        qs = qs.filter(role=request.query_params["role"])
    return Response(page(request, qs, lambda x: S.user(x, private=True)))


@api_view(["PATCH"])
def admin_user(request, pk):
    u = accounts.admin_set_user(require_role(request, "ADMIN"), pk, request.data.get("status"), request.data.get("role"))
    return Response(S.user(u, private=True))


@api_view(["GET"])
def admin_architects(request):
    require_role(request, "ADMIN")
    return Response([S.architect(a) for a in ArchitectProfile.objects.select_related("user").order_by("validated", "-created_at")])


@api_view(["PATCH"])
def admin_architect(request, pk):
    a = accounts.admin_set_architect(require_role(request, "ADMIN"), pk, request.data.get("validated"), request.data.get("active"))
    return Response(S.architect(a))


@api_view(["GET", "PUT", "PATCH"])
def admin_settings(request):
    require_role(request, "ADMIN")
    if request.method in ("PUT", "PATCH"):
        return Response(update_ai_settings(dict(request.data)))
    return Response(get_ai_settings())


@api_view(["GET"])
def admin_jobs(request):
    require_role(request, "ADMIN")
    qs = GenerationJob.objects.all()
    if request.query_params.get("status"):
        qs = qs.filter(status=request.query_params["status"])
    return Response(page(request, qs, S.job))
