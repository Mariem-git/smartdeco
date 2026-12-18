"""Notifications par e-mail (section 4.5). En développement, les e-mails s'affichent dans la console."""

import logging

from django.conf import settings
from django.core.mail import send_mail

log = logging.getLogger(__name__)


def _send(to: str, subject: str, body: str):
    try:
        send_mail(f"SmartDeco — {subject}", body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
    except Exception as exc:  # noqa: BLE001 — un e-mail raté ne doit jamais bloquer le parcours
        log.warning("E-mail non envoyé à %s : %s", to, exc)


def url(path: str) -> str:
    return settings.APP_URL.rstrip("/") + path


def verify_email(to, link):
    _send(
        to,
        "Confirmez votre adresse e-mail",
        f"Bienvenue sur SmartDeco !\n\nConfirmez votre adresse en ouvrant ce lien :\n{link}\n\nLe lien est valable 48 heures.",
    )


def reset_password(to, link):
    _send(
        to,
        "Réinitialisation du mot de passe",
        f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 1 heure) :\n{link}\n\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.",
    )


def draft_ready(to, project_id, name):
    _send(to, f"Votre brouillon « {name} » est prêt", f"Le brouillon IA de votre projet est prêt :\n{url(f'/projets/{project_id}/')}")


def architect_assigned(to, name):
    _send(to, "Nouveau projet assigné", f"Le projet « {name} » vous a été assigné. Ouvrez votre tableau de bord :\n{url('/architecte/')}")


def proposal_sent(to, project_id, name):
    _send(
        to, f"Nouvelle proposition pour « {name} »", f"Votre architecte vous a envoyé une proposition :\n{url(f'/projets/{project_id}/')}"
    )


def client_responded(to, name, label):
    _send(to, f"Réponse du client : {label}", f"Le client a répondu à votre proposition pour « {name} » : {label}.\n{url('/architecte/')}")
