from django.conf import settings
from django.db import models


def initial_state():
    return {"questions_asked": 0, "cited_product_ids": [], "pending_image": None}


class Conversation(models.Model):
    """Table 13 — dialogue avec l'agent conseiller."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Ouverte"
        PROJECT_CREATED = "PROJECT_CREATED", "Projet créé"
        CLOSED = "CLOSED", "Fermée"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="conversations")
    visitor_id = models.CharField(max_length=64, blank=True)  # mode visiteur (limité)
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="conversations")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    # questions posées, produits renvoyés par search_catalog, photo en attente, note, correction manuelle…
    state = models.JSONField(default=initial_state)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "conversations"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Conversation {self.pk}"


class Message(models.Model):
    """Table 14 — message du client, de l'agent, ou résultat d'outil."""

    class Role(models.TextChoices):
        CLIENT = "CLIENT"
        AGENT = "AGENT"
        TOOL = "TOOL"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=6, choices=Role.choices)
    content = models.TextField(blank=True)
    tool_call = models.JSONField(null=True, blank=True)  # appels d'outils, citations vérifiées…
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "messages"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.role} : {self.content[:40]}"
