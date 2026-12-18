from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models


class Project(models.Model):
    """Table 3."""

    class Mode(models.TextChoices):
        AI_ONLY = "AI_ONLY", "Brouillon IA seul"
        WITH_ARCHITECT = "WITH_ARCHITECT", "Avec un architecte"

    class Status(models.TextChoices):
        DRAFTING = "DRAFTING", "Brouillon en cours"
        DRAFT_READY = "DRAFT_READY", "Prêt"
        IN_REVIEW = "IN_REVIEW", "En révision"
        PROPOSAL_SENT = "PROPOSAL_SENT", "Proposition reçue"
        ACCEPTED = "ACCEPTED", "Acceptée"
        REJECTED = "REJECTED", "Refusée"
        ARCHIVED = "ARCHIVED", "Archivé"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projects")
    architect = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_projects"
    )
    name = models.CharField("nom", max_length=120)
    room_type = models.CharField("type de pièce", max_length=40, blank=True)
    budget = models.PositiveIntegerField("budget (DT)")
    wishes = models.TextField("souhaits", blank=True)
    style = models.CharField(max_length=40, blank=True)
    surface = models.FloatField("surface (m²)", null=True, blank=True)
    keep_furniture = ArrayField(models.CharField(max_length=80), default=list, blank=True)
    liked_colors = ArrayField(models.CharField(max_length=30), default=list, blank=True)
    avoid_colors = ArrayField(models.CharField(max_length=30), default=list, blank=True)
    palette = models.JSONField(null=True, blank=True)
    analysis = models.JSONField(null=True, blank=True)
    mode = models.CharField(max_length=16, choices=Mode.choices, default=Mode.AI_ONLY)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT_READY)
    archived = models.BooleanField(default=False)
    deleted_at = models.DateTimeField("supprimé le", null=True, blank=True)  # corbeille de 30 jours
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "projects"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["user", "deleted_at"]), models.Index(fields=["architect"])]

    def __str__(self):
        return self.name

    @property
    def cover(self):
        """Image la plus récente (vignette) ; utilise les images préchargées."""
        images = list(self.images.all())
        return max(images, key=lambda i: i.created_at) if images else None

    @property
    def latest_proposal(self):
        return self.proposals.order_by("-version").first()

    @property
    def palette_colors(self):
        return (self.palette or {}).get("colors", [])


class Image(models.Model):
    """Table 4 — photo d'origine, version recolorée ou rendu complet."""

    class Type(models.TextChoices):
        ORIGINAL = "ORIGINAL", "Photo"
        RECOLORED = "RECOLORED", "Version recolorée"
        RENDER = "RENDER", "Rendu complet"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="images")
    file = models.CharField(max_length=300)  # chemin dans le stockage
    type = models.CharField(max_length=10, choices=Type.choices)
    version = models.PositiveIntegerField(default=1)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    quality_score = models.FloatField(null=True, blank=True)
    thumb = models.SmallIntegerField("note", null=True, blank=True)  # +1 / -1
    feedback_reason = models.CharField(max_length=20, blank=True)
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "images"
        ordering = ["version", "created_at"]
        indexes = [models.Index(fields=["project", "type"])]

    def __str__(self):
        return f"{self.get_type_display()} v{self.version} ({self.project_id})"

    @property
    def url(self):
        from django.urls import reverse

        return reverse("projects:image_file", args=[self.pk])


class GenerationJob(models.Model):
    """Table 15 — tâche IA en file d'attente (Celery)."""

    class Type(models.TextChoices):
        ANALYZE = "ANALYZE"
        DRAFT = "DRAFT"
        RECOLOR = "RECOLOR"
        RENDER = "RENDER"
        EMBED = "EMBED"

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "En file d'attente"
        RUNNING = "RUNNING", "En cours"
        DONE = "DONE", "Terminée"
        FAILED = "FAILED", "Échec"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="jobs")
    type = models.CharField(max_length=10, choices=Type.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    progress = models.PositiveSmallIntegerField(default=0)
    step = models.CharField(max_length=120, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    error = models.TextField(blank=True)
    cache_key = models.CharField(max_length=64, blank=True)
    result = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "generation_jobs"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["project", "created_at"]), models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return f"{self.type} #{self.pk} ({self.status})"
