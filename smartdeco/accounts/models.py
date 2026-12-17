from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email obligatoire")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(role=User.Role.ADMIN, status=User.Status.ACTIVE, is_staff=True, is_superuser=True)
        extra.setdefault("name", "Administrateur")
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Table 1 — comptes : clients, architectes et admins."""

    class Role(models.TextChoices):
        CLIENT = "CLIENT", "Client"
        ARCHITECT = "ARCHITECT", "Architecte"
        ADMIN = "ADMIN", "Admin"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Email non vérifié"
        ACTIVE = "ACTIVE", "Actif"
        SUSPENDED = "SUSPENDED", "Suspendu"

    name = models.CharField("nom", max_length=120)
    email = models.EmailField(unique=True)
    google_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.CLIENT)
    city = models.CharField("ville", max_length=80, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    preferred_styles = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    average_budget = models.PositiveIntegerField(null=True, blank=True)
    favorite_colors = ArrayField(models.CharField(max_length=7), default=list, blank=True)
    photo_consent = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)  # accès à l'admin technique Django
    date_joined = models.DateTimeField("date d'inscription", default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        db_table = "users"

    def __str__(self):
        return f"{self.name} <{self.email}>"

    @property
    def is_active(self):  # Django refuse la connexion des comptes inactifs
        return self.status != self.Status.SUSPENDED

    @property
    def is_client(self):
        return self.role == self.Role.CLIENT

    @property
    def is_architect(self):
        return self.role == self.Role.ARCHITECT

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN


class ArchitectProfile(models.Model):
    """Table 2 — profil professionnel d'un architecte, validé par l'admin."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="architect_profile")
    bio = models.TextField(blank=True)
    specialties = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    city = models.CharField(max_length=80, blank=True)
    available = models.BooleanField("disponible", default=True)
    portfolio = ArrayField(models.URLField(), default=list, blank=True)
    validated = models.BooleanField("validé", default=False)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "architect_profiles"

    def __str__(self):
        return f"Architecte {self.user.name}"
