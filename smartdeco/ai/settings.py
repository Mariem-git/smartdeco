"""Accès aux réglages IA de Django (settings.AI)."""

from django.conf import settings


def ai_setting(key: str):
    return settings.AI[key]
