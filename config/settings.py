"""Réglages Django de SmartDeco (lus depuis les variables d'environnement / fichier .env)."""

import os
import sys
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path):
    """Chargement minimal d'un fichier .env (sans dépendance)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


load_dotenv(BASE_DIR / ".env")
env = os.environ.get


def env_bool(key: str, default: bool = False) -> bool:
    return env(key, str(default)).lower() in ("1", "true", "yes", "on")


DEBUG = env_bool("DEBUG", False)
SECRET_KEY = env("SECRET_KEY") or ("dev-insecure-secret-key-change-me" if DEBUG or "pytest" in sys.modules else None)
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY doit être défini (voir .env.example)")
ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
# Adresses locales toujours acceptées : un Codespace ouvert dans VS Code (ou un proxy) peut servir le site
# sur http://localhost:8000 tout en signalant HTTPS à Django, ce qui faisait échouer la vérification CSRF.
CSRF_TRUSTED_ORIGINS += [
    f"{scheme}://{host}{port}" for scheme in ("http", "https") for host in ("localhost", "127.0.0.1") for port in ("", ":8000")
]
APP_URL = env("APP_URL", "http://localhost:8000")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "smartdeco.core",
    "smartdeco.accounts",
    "smartdeco.catalog",
    "smartdeco.projects",
    "smartdeco.proposals",
    "smartdeco.agent",
    "smartdeco.ai",
    "smartdeco.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "smartdeco.core.middleware.SecurityHeadersMiddleware",
    "smartdeco.core.middleware.DomainErrorMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "smartdeco.core.context.site",
            ]
        },
    }
]

# ---------- Base de données : PostgreSQL + pgvector ----------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "smartdeco"),
        "USER": env("POSTGRES_USER", "smartdeco"),
        "PASSWORD": env("POSTGRES_PASSWORD", "smartdeco"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}
if env("DATABASE_URL"):  # hébergeurs (Railway, Render…) : une seule URL postgresql://utilisateur:mdp@hôte:port/base
    from urllib.parse import unquote, urlparse

    _u = urlparse(env("DATABASE_URL"))
    DATABASES["default"].update(
        NAME=_u.path.lstrip("/"),
        USER=unquote(_u.username or ""),
        PASSWORD=unquote(_u.password or ""),
        HOST=_u.hostname or "",
        PORT=str(_u.port or 5432),
    )
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# bcrypt en priorité (exigence de sécurité 11.1), PBKDF2 en repli.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"

# ---------- Langues : français, arabe, anglais ----------
LANGUAGE_CODE = "fr"
LANGUAGES = [("fr", "Français"), ("ar", "العربية"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
USE_TZ = True

# ---------- Fichiers ----------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))
MEDIA_URL = "/media/"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
if env("STORAGE_DRIVER") == "s3":
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("S3_BUCKET"),
            "region_name": env("S3_REGION") or None,
            "endpoint_url": env("S3_ENDPOINT") or None,
            "access_key": env("S3_ACCESS_KEY_ID"),
            "secret_key": env("S3_SECRET_ACCESS_KEY"),
            "querystring_auth": True,
        },
    }
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024

# ---------- API REST : JWT + session ----------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "smartdeco.core.api.exception_handler",
    "DEFAULT_THROTTLE_RATES": {"auth": "20/min", "agent": "30/min"},
}
SIMPLE_JWT = {"ACCESS_TOKEN_LIFETIME": timedelta(days=1), "REFRESH_TOKEN_LIFETIME": timedelta(days=7)}

# ---------- Redis, cache, Celery ----------
REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = None
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BEAT_SCHEDULE = {
    "vider-corbeille": {"task": "smartdeco.projects.tasks.purge_trash", "schedule": 24 * 3600},
    "embeddings-manquants": {"task": "smartdeco.catalog.tasks.embed_missing", "schedule": 3600},
}

# ---------- Email ----------
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("SMTP_HOST", "localhost")
EMAIL_PORT = int(env("SMTP_PORT", "25"))
EMAIL_HOST_USER = env("SMTP_USER", "")
EMAIL_HOST_PASSWORD = env("SMTP_PASS", "")
EMAIL_USE_TLS = env_bool("SMTP_TLS", False)
DEFAULT_FROM_EMAIL = env("MAIL_FROM", "SmartDeco <no-reply@smartdeco.tn>")
EMAIL_VERIFICATION = env_bool("EMAIL_VERIFICATION", False)

# ---------- Connexion Google ----------
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", "")

# ---------- IA ----------
AI = {
    "LITE_MODE": env_bool("AI_LITE_MODE", True),  # True : sans PyTorch (démo rapide) ; False : CLIP, SegFormer, SAM
    "CLIP_MODEL": env("CLIP_MODEL", "openai/clip-vit-base-patch32"),
    "SEGFORMER_MODEL": env("SEGFORMER_MODEL", "nvidia/segformer-b2-finetuned-ade-512-512"),
    "SAM_CHECKPOINT": env("SAM_CHECKPOINT", ""),
    "SAM_MODEL_TYPE": env("SAM_MODEL_TYPE", "vit_b"),
    "DEVICE": env("AI_DEVICE", "auto"),
    "LLM_BASE_URL": env("LLM_BASE_URL", "https://api.groq.com/openai/v1"),
    "LLM_API_KEY": env("LLM_API_KEY", ""),
    "LLM_MODEL": env("LLM_MODEL", "llama-3.3-70b-versatile"),
    "RENDER_API_URL": env("RENDER_API_URL", ""),
    "RENDER_API_KEY": env("RENDER_API_KEY", ""),
    "QUOTA_DRAFTS_PER_DAY": int(env("QUOTA_DRAFTS_PER_DAY", "10")),
    "QUOTA_AGENT_MESSAGES_PER_DAY": int(env("QUOTA_AGENT_MESSAGES_PER_DAY", "60")),
    "QUOTA_VISITOR_MESSAGES_PER_DAY": int(env("QUOTA_VISITOR_MESSAGES_PER_DAY", "8")),
    "AGENT_RAG": env("AGENT_RAG", "on") != "off",
}

# ---------- Sécurité ----------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG and env_bool("SECURE_COOKIES", True)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# En production derrière HTTPS : SECURE_SSL_REDIRECT=true et SECURE_HSTS_SECONDS=31536000 (voir docs/DEPLOIEMENT-EN-LIGNE.md).
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0") or 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

# ---------- Supervision (Sentry) ----------
SENTRY_DSN = env("SENTRY_DSN", "")
if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.1, send_default_pii=False)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

# Les requêtes HTTP sortantes (modèle de langage) ne sont pas journalisées une par une.
import logging  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)
