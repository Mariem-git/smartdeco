from django.conf import settings
from django.db import models

from smartdeco.catalog.models import Product
from smartdeco.projects.models import Project


class Proposal(models.Model):
    """Table 9 — brouillon IA ou proposition d'architecte, versionnée."""

    class Status(models.TextChoices):
        AI_DRAFT = "AI_DRAFT", "Brouillon IA"
        IN_REVIEW = "IN_REVIEW", "En cours de révision"
        SENT = "SENT", "Envoyée"
        CHANGES_REQUESTED = "CHANGES_REQUESTED", "Modification demandée"
        ACCEPTED = "ACCEPTED", "Acceptée"
        REJECTED = "REJECTED", "Refusée"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="proposals")
    architect = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="proposals")
    version = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AI_DRAFT)
    note = models.TextField(blank=True)
    palette = models.JSONField(null=True, blank=True)
    image = models.ForeignKey("projects.Image", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    estimated_budget = models.PositiveIntegerField(default=0)
    checks = models.JSONField(null=True, blank=True)  # résultat du contrôle automatique
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "proposals"
        ordering = ["-version"]
        unique_together = [("project", "version")]

    def __str__(self):
        return f"{self.project} — v{self.version}"

    @property
    def total(self):
        return sum(i.product.price * i.quantity for i in self.items.all())

    @property
    def remaining(self):
        return self.project.budget - self.total

    @property
    def palette_colors(self):
        return (self.palette or {}).get("colors", [])


class ProposalItem(models.Model):
    """Table 10."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField("quantité", default=1)
    comment = models.CharField("commentaire", max_length=500, blank=True)

    class Meta:
        db_table = "proposal_items"
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} × {self.product}"

    @property
    def subtotal(self):
        return self.product.price * self.quantity


class ProposalComment(models.Model):
    """Table 11."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "proposal_comments"
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} : {self.content[:40]}"


class ShoppingItem(models.Model):
    """Table 12 — liste d'achat du projet."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="shopping_items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    frozen = models.BooleanField(default=False)  # figée après acceptation

    class Meta:
        db_table = "shopping_items"
        unique_together = [("project", "product")]
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} × {self.product}"

    @property
    def subtotal(self):
        return self.product.price * self.quantity
