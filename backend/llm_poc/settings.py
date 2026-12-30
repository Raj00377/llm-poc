import os
import sys

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "app"))

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG      = os.environ.get("DJANGO_DEBUG", "False") == "True"
# Developer feature: lets "/remember <fact>" in the chat save a memory directly.
REMEMBER_COMMAND_ENABLED = os.environ.get("REMEMBER_COMMAND_ENABLED", "False") == "True"
# Log what the background learning reads and saves (profile and memories).
LOG_PROFILING = os.environ.get("LOG_PROFILING", "False") == "True"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",          # allow React to talk to Django
    "chat",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",   # must be first
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "llm_poc.urls"

# ── Supabase PostgreSQL ──────────────────────────────
DATABASES = {
    "default": {
        "ENGINE":   "django.db.backends.postgresql",
        "NAME":     os.environ["DB_NAME"],
        "USER":     os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST":     os.environ["DB_HOST"],
        "PORT":     os.environ.get("DB_PORT", "5432"),
        "OPTIONS":  {
              "sslmode": "require",
              "options": "-c search_path=llm_poc",
        },
    }
}

# ── CORS — allow React dev server ────────────────────
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
CORS_ALLOW_CREDENTIALS = True

# ── Static files ─────────────────────────────────────
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {
        "context_processors": [
            "django.template.context_processors.debug",
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
        ]
    },
}]
# ── Logging ──────────────────────────────────────────
# The console shows the model's reply to the user (chat.services.llm) and errors.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "chat": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "chat.services.llm": {"level": "INFO", "handlers": ["console"], "propagate": False},
        **{
            f"chat.services.{name}": {"level": "INFO" if LOG_PROFILING else "WARNING"}
            for name in ("analyser", "consolidation")
        },
        "django.server": {"handlers": ["console"], "level": "WARNING", "propagate": False},  # no line per request
    },
}

AUTH_USER_MODEL = "chat.User"

AUTHENTICATION_BACKENDS = [
    "chat.authentication.PrimaryUserBackend",
]