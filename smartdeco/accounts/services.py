"""Comptes : inscription, vérification d'e-mail, mot de passe oublié, Google, profil, administration des comptes."""

from __future__ import annotations

from urllib.parse import urlencode

import httpx
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext as _

from smartdeco.core import mail
from smartdeco.core.errors import BadRequest, Conflict, Forbidden, NotFound

from .models import ArchitectProfile, User

VERIFY_SALT, RESET_SALT = "smartdeco.verify", "smartdeco.reset"


def _check_password(password: str, user=None):
    try:
        validate_password(password, user)
    except ValidationError as exc:
        raise BadRequest(_(" ").join(exc.messages)) from exc


def register(
    name: str,
    email: str,
    password: str,
    role: str = "CLIENT",
    city: str = "",
    photo_consent: bool = False,
    bio: str = "",
    specialties: list[str] | None = None,
) -> User:
    """Inscription d'un client ou d'un architecte (l'architecte doit ensuite être validé par l'admin)."""
    email = (email or "").strip().lower()
    name = (name or "").strip()
    if not name or not email:
        raise BadRequest(_("Nom et e-mail obligatoires"))
    if role not in ("CLIENT", "ARCHITECT"):
        raise BadRequest(_("Rôle invalide"))
    if User.objects.filter(email=email).exists():
        raise Conflict(_("Un compte existe déjà avec cet e-mail"))
    _check_password(password)
    status = User.Status.PENDING if settings.EMAIL_VERIFICATION else User.Status.ACTIVE
    with transaction.atomic():
        user = User.objects.create_user(
            email, password, name=name[:120], role=role, city=city[:80], status=status, photo_consent=photo_consent
        )
        if role == "ARCHITECT":
            ArchitectProfile.objects.create(user=user, bio=bio, specialties=specialties or [], city=city, validated=False)
    if settings.EMAIL_VERIFICATION:
        token = signing.dumps({"uid": user.id}, salt=VERIFY_SALT)
        mail.verify_email(user.email, mail.url(reverse("accounts:verify", args=[token])))
    return user


def verify_email(token: str) -> User:
    try:
        uid = signing.loads(token, salt=VERIFY_SALT, max_age=48 * 3600)["uid"]
    except signing.BadSignature as exc:
        raise BadRequest(_("Lien invalide ou expiré")) from exc
    user = User.objects.filter(pk=uid).first()
    if not user:
        raise NotFound(_("Compte introuvable"))
    if user.status == User.Status.PENDING:
        user.status = User.Status.ACTIVE
        user.save(update_fields=["status"])
    return user


def check_login(user: User | None):
    if user is None:
        raise BadRequest(_("E-mail ou mot de passe incorrect"))
    if user.status == User.Status.SUSPENDED:
        raise Forbidden(_("Compte suspendu"))
    if user.status == User.Status.PENDING:
        raise Forbidden(_("Confirmez d'abord votre adresse e-mail"))


def forgot_password(email: str):
    """Envoie un lien valable 1 heure. Ne révèle jamais si l'adresse existe."""
    user = User.objects.filter(email=(email or "").strip().lower()).first()
    if user and user.status != User.Status.SUSPENDED:
        token = signing.dumps({"uid": user.id, "h": user.password[-10:]}, salt=RESET_SALT)
        mail.reset_password(user.email, mail.url(reverse("accounts:reset", args=[token])))


def reset_password(token: str, password: str) -> User:
    try:
        data = signing.loads(token, salt=RESET_SALT, max_age=3600)
    except signing.BadSignature as exc:
        raise BadRequest(_("Lien invalide ou expiré")) from exc
    user = User.objects.filter(pk=data["uid"]).first()
    if not user or user.password[-10:] != data["h"]:  # le lien n'est utilisable qu'une fois
        raise BadRequest(_("Lien invalide ou expiré"))
    _check_password(password, user)
    user.set_password(password)
    if user.status == User.Status.PENDING:
        user.status = User.Status.ACTIVE
    user.save()
    return user


# ---------------------------------------------------------------- Google


def google_auth_url(state: str, redirect_uri: str) -> str:
    if not settings.GOOGLE_CLIENT_ID:
        raise BadRequest(_("Connexion Google non configurée"))
    q = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q)


def login_with_google(code: str, redirect_uri: str) -> User:
    if not settings.GOOGLE_CLIENT_ID:
        raise BadRequest(_("Connexion Google non configurée"))
    tok = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    if tok.status_code != 200:
        raise BadRequest(_("Échec de la connexion Google"))
    info = httpx.get(
        "https://openidconnect.googleapis.com/v1/userinfo", headers={"authorization": f"Bearer {tok.json()['access_token']}"}, timeout=15
    ).json()
    if not info.get("email_verified"):
        raise BadRequest(_("Adresse Google non vérifiée"))
    email = info["email"].lower()
    user = User.objects.filter(google_id=info["sub"]).first() or User.objects.filter(email=email).first()
    if not user:
        user = User.objects.create_user(
            email, None, name=info.get("name") or email.split("@")[0], google_id=info["sub"], status=User.Status.ACTIVE
        )
    elif not user.google_id:
        user.google_id = info["sub"]
        if user.status == User.Status.PENDING:
            user.status = User.Status.ACTIVE
        user.save()
    if user.status == User.Status.SUSPENDED:
        raise Forbidden(_("Compte suspendu"))
    return user


# ---------------------------------------------------------------- profil


def update_profile(user: User, data: dict) -> User:
    if "name" in data and data["name"].strip():
        user.name = data["name"].strip()[:120]
    if "city" in data:
        user.city = (data["city"] or "")[:80]
    if "preferred_styles" in data:
        user.preferred_styles = [s.strip()[:40] for s in data["preferred_styles"] if s.strip()][:10]
    if "favorite_colors" in data:
        user.favorite_colors = [s.strip()[:30] for s in data["favorite_colors"] if s.strip()][:10]
    if "average_budget" in data:
        v = data["average_budget"]
        user.average_budget = int(v) if v not in (None, "") else None
    if "photo_consent" in data:
        user.photo_consent = bool(data["photo_consent"])
    if data.get("new_password"):
        if user.has_usable_password() and not user.check_password(data.get("current_password") or ""):
            raise BadRequest(_("Mot de passe actuel incorrect"))
        _check_password(data["new_password"], user)
        user.set_password(data["new_password"])
    user.save()
    if user.is_architect and "architect" in data:
        a = data["architect"]
        prof, _created = ArchitectProfile.objects.get_or_create(user=user)
        for f in ("bio", "city"):
            if f in a:
                setattr(prof, f, a[f] or "")
        if "specialties" in a:
            prof.specialties = [s.strip()[:40] for s in a["specialties"] if s.strip()][:12]
        if "portfolio" in a:
            prof.portfolio = [u.strip() for u in a["portfolio"] if u.strip().startswith(("http://", "https://"))][:12]
        if "available" in a:
            prof.available = bool(a["available"])
        prof.save()
    return user


def delete_account(actor: User, user_id) -> None:
    """Droit à l'effacement : le compte et ses projets, photos et conversations sont supprimés."""
    from smartdeco.projects.services import delete_project

    if actor.id != int(user_id) and not actor.is_admin:
        raise Forbidden(_("Accès refusé"))
    user = User.objects.filter(pk=user_id).first()
    if not user:
        raise NotFound(_("Compte introuvable"))
    for p in user.projects.all():
        p.deleted_at = p.deleted_at or p.updated_at
        p.save(update_fields=["deleted_at"])
        delete_project(user, p.id, permanent=True)
    user.delete()


def admin_set_user(actor: User, user_id, status: str | None = None, role: str | None = None) -> User:
    if not actor.is_admin:
        raise Forbidden(_("Réservé à l'administrateur"))
    user = User.objects.filter(pk=user_id).first()
    if not user:
        raise NotFound(_("Compte introuvable"))
    if user.id == actor.id:
        raise BadRequest(_("Vous ne pouvez pas modifier votre propre compte ici"))
    if status:
        if status not in User.Status.values:
            raise BadRequest(_("Statut invalide"))
        user.status = status
    if role:
        if role not in User.Role.values:
            raise BadRequest(_("Rôle invalide"))
        user.role = role
        if role == "ARCHITECT":
            ArchitectProfile.objects.get_or_create(user=user, defaults={"city": user.city})
    user.save()
    return user


def admin_set_architect(actor: User, user_id, validated=None, active=None) -> ArchitectProfile:
    if not actor.is_admin:
        raise Forbidden(_("Réservé à l'administrateur"))
    prof = ArchitectProfile.objects.filter(user_id=user_id).first()
    if not prof:
        raise NotFound(_("Architecte introuvable"))
    if validated is not None:
        prof.validated = bool(validated)
    if active is not None:
        prof.active = bool(active)
    prof.save()
    return prof
