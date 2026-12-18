import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from smartdeco.catalog.models import Style
from smartdeco.core.errors import DomainError

from . import services
from .models import User


def _next(request, default="core:home"):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return nxt
    return reverse(default)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    email = ""
    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""
        user = authenticate(request, email=email, password=password)
        try:
            if user is None:
                u = User.objects.filter(email=email).first()
                if u and u.status == User.Status.SUSPENDED and u.check_password(password):
                    services.check_login(u)
            services.check_login(user)
        except DomainError as exc:
            messages.error(request, _(exc.message))
        else:
            login(request, user)
            return redirect(_next(request))
    return render(request, "accounts/login.html", {"email": email, "next": request.GET.get("next", "")})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("core:home")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    form = {"role": request.GET.get("role", "CLIENT")}
    if request.method == "POST":
        form = request.POST.dict()
        if form.get("password") != form.get("password2"):
            messages.error(request, _("Les deux mots de passe ne correspondent pas."))
        else:
            try:
                user = services.register(
                    form.get("name", ""),
                    form.get("email", ""),
                    form.get("password", ""),
                    form.get("role", "CLIENT"),
                    form.get("city", ""),
                    bool(form.get("photo_consent")),
                    form.get("bio", ""),
                    [s.strip() for s in form.get("specialties", "").split(",") if s.strip()],
                )
            except DomainError as exc:
                messages.error(request, _(exc.message))
            else:
                if user.status == User.Status.ACTIVE:
                    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                    if user.is_architect:
                        messages.info(request, _("Votre profil d'architecte sera visible après validation par l'administrateur."))
                    return redirect("core:home")
                messages.success(request, _("Compte créé. Ouvrez le lien reçu par e-mail pour l'activer."))
                return redirect("accounts:login")
    return render(request, "accounts/register.html", {"form": form})


def verify_view(request, token):
    try:
        services.verify_email(token)
        messages.success(request, _("Adresse e-mail confirmée. Vous pouvez vous connecter."))
    except DomainError as exc:
        messages.error(request, _(exc.message))
    return redirect("accounts:login")


def forgot_view(request):
    if request.method == "POST":
        services.forgot_password(request.POST.get("email", ""))
        messages.success(request, _("Si un compte existe pour cette adresse, un lien de réinitialisation vient d'être envoyé."))
        return redirect("accounts:login")
    return render(request, "accounts/forgot.html")


def reset_view(request, token):
    if request.method == "POST":
        if request.POST.get("password") != request.POST.get("password2"):
            messages.error(request, _("Les deux mots de passe ne correspondent pas."))
        else:
            try:
                services.reset_password(token, request.POST.get("password", ""))
            except DomainError as exc:
                messages.error(request, _(exc.message))
            else:
                messages.success(request, _("Mot de passe modifié. Vous pouvez vous connecter."))
                return redirect("accounts:login")
    return render(request, "accounts/reset.html")


def google_start(request):
    state = secrets.token_urlsafe(24)
    request.session["google_state"] = state
    try:
        return redirect(services.google_auth_url(state, request.build_absolute_uri(reverse("accounts:google_callback"))))
    except DomainError as exc:
        messages.error(request, _(exc.message))
        return redirect("accounts:login")


def google_callback(request):
    if not request.GET.get("code") or request.GET.get("state") != request.session.pop("google_state", None):
        messages.error(request, _("Échec de la connexion Google"))
        return redirect("accounts:login")
    try:
        user = services.login_with_google(request.GET["code"], request.build_absolute_uri(reverse("accounts:google_callback")))
    except DomainError as exc:
        messages.error(request, _(exc.message))
        return redirect("accounts:login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("core:home")


def _list(value):
    return [s.strip() for s in (value or "").split(",") if s.strip()]


@login_required
def profile_view(request):
    user = request.user
    if request.method == "POST":
        action = request.POST.get("action", "profile")
        if action == "delete":
            if request.POST.get("confirm") != user.email:
                messages.error(request, _("Saisissez votre adresse e-mail pour confirmer la suppression."))
                return redirect("accounts:profile")
            services.delete_account(user, user.id)
            logout(request)
            messages.success(request, _("Votre compte et vos données ont été supprimés."))
            return redirect("core:home")
        data = {}
        if action == "password":
            data = {"current_password": request.POST.get("current_password"), "new_password": request.POST.get("new_password")}
        else:
            data = {
                "name": request.POST.get("name", ""),
                "city": request.POST.get("city", ""),
                "preferred_styles": request.POST.getlist("preferred_styles"),
                "favorite_colors": _list(request.POST.get("favorite_colors")),
                "average_budget": request.POST.get("average_budget"),
                "photo_consent": bool(request.POST.get("photo_consent")),
            }
            if user.is_architect:
                data["architect"] = {
                    "bio": request.POST.get("bio", ""),
                    "specialties": _list(request.POST.get("specialties")),
                    "portfolio": _list(request.POST.get("portfolio")),
                    "available": bool(request.POST.get("available")),
                    "city": request.POST.get("city", ""),
                }
        try:
            services.update_profile(user, data)
        except DomainError as exc:
            messages.error(request, _(exc.message))
        else:
            if action == "password":
                from django.contrib.auth import update_session_auth_hash

                update_session_auth_hash(request, user)
            messages.success(request, _("Modifications enregistrées."))
        return redirect("accounts:profile")
    return render(
        request,
        "accounts/profile.html",
        {
            "styles": Style.objects.all(),
            "profile": getattr(user, "architect_profile", None),
            "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
        },
    )
