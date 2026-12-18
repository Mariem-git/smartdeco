from django.conf import settings
from django.utils.translation import gettext as _


def site(request):
    """Variables communes à toutes les pages, dont les textes traduits utilisés par le JavaScript."""
    js = {
        "error": _("Une erreur est survenue."),
        "confirm": _("Confirmer cette action ?"),
        "saved": _("Enregistré."),
        "failed": _("La génération a échoué"),
        "thinking": _("L'assistant réfléchit…"),
        "newConv": _("Nouvelle conversation"),
        "correct": _("Corriger"),
        "correctPrompt": _("Corrigez votre message :"),
        "copied": _("Lien copié dans le presse-papiers."),
        "noResult": _("Aucun résultat"),
        "add": _("Ajouter"),
        "remove": _("Retirer"),
        "thanks": _("Merci pour votre note !"),
        "projectCreated": _("Projet créé"),
        "open": _("Ouvrir"),
        "messages": _("messages"),
        "deleteConv": _("Supprimer cette conversation ?"),
        "photo": _("Photo jointe"),
        "draftReady": _("Brouillon prêt !"),
        "total": _("Total"),
        "remaining": _("Reste"),
    }
    return {"GOOGLE_LOGIN_ENABLED": bool(settings.GOOGLE_CLIENT_ID), "APP_URL": settings.APP_URL, "JS_I18N": js}
