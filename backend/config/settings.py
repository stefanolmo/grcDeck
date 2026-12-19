"""Impostazioni di grcDeck. Tutta la configurazione arriva da variabili d'ambiente."""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def env_bool(name: str, default: bool = False) -> bool:
    value = env(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in (env(name, default) or "").split(",") if v.strip()]


DEBUG = env_bool("GRC_DEBUG", False)

SECRET_KEY = env("GRC_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG and not env_bool("GRC_TESTING", False):
        raise RuntimeError("GRC_SECRET_KEY è obbligatoria (o GRC_DEBUG=1 in sviluppo).")
    SECRET_KEY = "insecure-dev-key-do-not-use-in-production"  # noqa: S105

ALLOWED_HOSTS = env_list("GRC_ALLOWED_HOSTS", "localhost,127.0.0.1")
# URL pubblico dell'app (usato per i redirect dopo il login SSO e per il redirect_uri di Entra).
PUBLIC_URL = (env("GRC_PUBLIC_URL", "http://localhost:5173") or "").rstrip("/")
# L'origine pubblica è trusted per il CSRF (dietro proxy/dev-server l'Origin non coincide con l'Host interno).
CSRF_TRUSTED_ORIGINS = [PUBLIC_URL, *env_list("GRC_CSRF_TRUSTED_ORIGINS")]

# --- Moduli ----------------------------------------------------------------------------
from apps.core.modules import MODULE_KEYS  # noqa: E402

DISABLED_MODULES = set(env_list("GRC_DISABLED_MODULES"))
# «Controlli e framework» riferisce gli scenari di rischio (mappatura rischi↔requisiti): non si può spegnere «risk» da solo.
if "risk" in DISABLED_MODULES and "compliance" not in DISABLED_MODULES:
    DISABLED_MODULES.discard("risk")
SECTION_APPS = [
    f"apps.{key}"
    for key in MODULE_KEYS
    if key not in {"dashboard", "administration"} and key not in DISABLED_MODULES
]

# App di infrastruttura (non sono sezioni dell'interfaccia): cataloghi, import/export, job, notifiche.
SYSTEM_APPS = [
    "apps.catalogs",
    "apps.importexport",
    "apps.jobs",
    "apps.notifications",
    "apps.questionnaires",
    "apps.dashboard",  # aggregazioni di sola lettura per la Dashboard (§14)
    "apps.portal",  # portale fornitori (§9.6): API /api/portal/, credenziali proprie  # motore trasversale (§8): usato da terze parti, DPIA, audit, BIA
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.core",
    "apps.accounts",
    "apps.entities",
    *SYSTEM_APPS,
    *SECTION_APPS,
]

if env_bool("GRC_TESTING", False) or "pytest" in sys.modules:
    INSTALLED_APPS.append("tests.testapp")  # entità fittizia per i test del motore

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.UserLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("GRC_DB_NAME", "grcdeck"),
        "USER": env("GRC_DB_USER", "grc"),
        "PASSWORD": env("GRC_DB_PASSWORD", "grc"),
        "HOST": env("GRC_DB_HOST", "localhost"),
        "PORT": env("GRC_DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

# --- Autenticazione --------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.EmailBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_LOCAL_ENABLED = env_bool("GRC_AUTH_LOCAL_ENABLED", True)
LOGIN_MAX_FAILURES = int(env("GRC_LOGIN_MAX_FAILURES", "5"))  # tentativi falliti per email...
LOGIN_LOCKOUT_MINUTES = int(env("GRC_LOGIN_LOCKOUT_MINUTES", "15"))  # ...in questa finestra
LOGIN_THROTTLE_RATE = env("GRC_LOGIN_THROTTLE_RATE", "20/min")

# Microsoft Entra ID (OpenID Connect, authorization code + PKCE). Abilitato se tenant e client sono presenti.
ENTRA_TENANT_ID = env("GRC_ENTRA_TENANT_ID")
ENTRA_CLIENT_ID = env("GRC_ENTRA_CLIENT_ID")
ENTRA_CLIENT_SECRET = env("GRC_ENTRA_CLIENT_SECRET")
ENTRA_ENABLED = bool(ENTRA_TENANT_ID and ENTRA_CLIENT_ID and ENTRA_CLIENT_SECRET)
# Se True un utente Entra sconosciuto viene creato al primo accesso con il ruolo di default.
ENTRA_AUTO_PROVISION = env_bool("GRC_ENTRA_AUTO_PROVISION", False)
ENTRA_DEFAULT_ROLE = env("GRC_ENTRA_DEFAULT_ROLE", "viewer")

# --- API -------------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

# --- Sessioni e cookie -----------------------------------------------------------------
# Cookie "Secure": sempre con PUBLIC_URL https (un vecchio GRC_SECURE_COOKIES=0 non può disattivarli);
# su HTTP il browser li scarterebbe e il login (CSRF) fallirebbe, quindi lì restano disattivi salvo override.
SECURE_COOKIES = PUBLIC_URL.startswith("https://") or env_bool("GRC_SECURE_COOKIES", False)
CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"
SESSION_COOKIE_SECURE = SECURE_COOKIES
CSRF_COOKIE_SECURE = SECURE_COOKIES
SESSION_COOKIE_SAMESITE = "Lax"  # Lax serve al ritorno dal redirect di Entra
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # la SPA legge il token e lo rimanda in X-CSRFToken
SESSION_COOKIE_AGE = int(env("GRC_SESSION_HOURS", "12")) * 3600
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("GRC_BEHIND_PROXY") else None
)
X_FRAME_OPTIONS = "DENY"
SECURE_HSTS_SECONDS = int(env("GRC_HSTS_SECONDS", "0"))  # attivare solo con HTTPS definitivo

# --- Lingue ----------------------------------------------------------------------------
LANGUAGE_CODE = "it"
LANGUAGES = [("it", "Italiano"), ("en", "English")]
TIME_ZONE = env("GRC_TIME_ZONE", "Europe/Rome")
USE_I18N = True
USE_TZ = True

# --- Static / media --------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
MEDIA_ROOT = Path(env("GRC_MEDIA_ROOT", str(BASE_DIR / "media")))
MAX_UPLOAD_MB = int(env("GRC_MAX_UPLOAD_MB", "25"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("GRC_LOG_LEVEL", "INFO")},
}

# L'unicità dell'email è garantita da un vincolo case-insensitive (Lower(email)), non da unique=True.
SILENCED_SYSTEM_CHECKS = ["auth.W004"]
