import json

import pytest


@pytest.fixture(autouse=True)
def _isolated(settings, tmp_path):
    """Tests sans Redis ni service externe : cache mémoire, tâches Celery exécutées immédiatement, fichiers temporaires."""
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.MEDIA_ROOT = str(tmp_path)
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.AI = {**settings.AI, "LITE_MODE": True, "AGENT_RAG": True}
    from config.celery import app

    app.conf.task_always_eager = True
    from django.core.cache import cache

    cache.clear()
    yield


@pytest.fixture
def seeded(db):
    from django.core.management import call_command

    call_command("seed", verbosity=0)


@pytest.fixture
def users(seeded):
    from smartdeco.accounts.models import User

    return {r: User.objects.get(email=f"{r}@smartdeco.tn") for r in ("client", "architecte", "admin")}


@pytest.fixture
def api(users):
    from rest_framework.test import APIClient

    def make(role):
        c = APIClient()
        c.force_authenticate(users[role])
        return c

    return make


class FakeLLM:
    """Modèle de langage scripté : une liste de réponses (texte ou appels d'outils) rendues dans l'ordre."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, messages, tools=None, model=None, **kw):
        self.calls.append({"messages": messages, "tools": [t["function"]["name"] for t in tools or []]})
        step = self.script.pop(0) if self.script else "D'accord."
        if isinstance(step, dict):
            return {
                "content": None,
                "tool_calls": [
                    {
                        "id": f"c{len(self.calls)}",
                        "type": "function",
                        "function": {"name": step["tool"], "arguments": json.dumps(step["args"])},
                    }
                ],
            }
        if callable(step):
            return {"content": step(messages), "tool_calls": []}
        return {"content": step, "tool_calls": []}


@pytest.fixture
def fake_llm(monkeypatch):
    def install(script):
        fake = FakeLLM(script)
        monkeypatch.setattr("smartdeco.ai.llm.chat", fake)
        return fake

    return install
