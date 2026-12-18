from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from smartdeco.catalog.models import Product, Style


def role_required(*roles):
    """Page réservée à certains rôles (matrice des droits, section 2)."""

    def deco(view):
        @wraps(view)
        @login_required
        def wrapped(request, *a, **kw):
            if request.user.role not in roles:
                raise PermissionDenied
            return view(request, *a, **kw)

        return wrapped

    return deco


def home(request):
    if request.user.is_authenticated:
        if request.user.is_architect:
            return redirect("architect:dashboard")
        if request.user.is_admin:
            return redirect("gestion:dashboard")
    return render(
        request,
        "core/home.html",
        {
            "styles": Style.objects.all()[:9],
            "featured": Product.objects.select_related("category").filter(active=True).order_by("?")[:4],
        },
    )


def health(request):
    from django.db import connection
    from django.http import JsonResponse

    connection.ensure_connection()
    return JsonResponse({"status": "ok"})
