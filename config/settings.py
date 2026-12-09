"""
Zenvio platformasi uchun Django sozlamalari.

Barcha maxfiy qiymatlar muhit o'zgaruvchilari (.env) orqali beriladi.
Production muhitida DEBUG=False va haqiqiy SECRET_KEY majburiy.
"""
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    value = os.environ.get(key)
    return default if value is None or value == "" else value


def env_bool(key, default=False):
    return str(env(key, str(default))).strip().lower() in ("1", "true", "yes", "on")


def env_list(key, default=""):
    return [item.strip() for item in str(env(key, default)).split(",") if item.strip()]


def env_int(key, default=0):
    try:
        return int(env(key, str(default)))
    except (TypeError, ValueError):
        return int(default)


def env_decimal(key, default="0"):
    try:
        return Decimal(str(env(key, str(default))))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(str(default))


def env_json(key, default=None):
    raw = env(key, "")
    if not raw:
        return default if default is not None else {}
    try:
        return json.loads(raw)
    except ValueError:
        return default if default is not None else {}



DEBUG = env_bool("DJANGO_DEBUG", False)
_DEV_SECRET_KEY = "dev-insecure-key-change-me-zenvio-2026"
SECRET_KEY = env("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
_IS_TESTING = any(arg in {"test", "pytest"} for arg in sys.argv)
if not DEBUG and not _IS_TESTING and SECRET_KEY == _DEV_SECRET_KEY:
    raise ImproperlyConfigured(
        "Production muhitida DJANGO_SECRET_KEY majburiy. .env faylida uzun tasodifiy kalit kiriting."
    )
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "apps.core",
    "apps.accounts",
    "apps.workspaces",
    "apps.channels",
    "apps.inbox",
    "apps.contacts",
    "apps.catalog",
    "apps.knowledge",
    "apps.ai",
    "apps.automation",
    "apps.orders",
    "apps.billing",
    "apps.usage",
    "apps.notifications",
    "apps.audit",
    "apps.platform_admin",
]

MIDDLEWARE = [
    "apps.core.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.WorkspaceMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "apps.core.context_processors.workspace_context",
                "apps.core.context_processors.company_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

if env("POSTGRES_DB") and not _IS_TESTING:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB"),
            "USER": env("POSTGRES_USER", "postgres"),
            "PASSWORD": env("POSTGRES_PASSWORD", ""),
            "HOST": env("POSTGRES_HOST", "localhost"),
            "PORT": env("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"

if _IS_TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "uz"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "app:dashboard"
LOGOUT_REDIRECT_URL = "public:home"

EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Zenvio <no-reply@zenvio.uz>")
EMAIL_VERIFICATION_MAX_AGE = env_int("EMAIL_VERIFICATION_MAX_AGE", 60 * 60 * 24 * 3)
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 10)

SMS_PROVIDER = env("SMS_PROVIDER", "console" if DEBUG else "").strip().lower()
ESKIZ_EMAIL = env("ESKIZ_EMAIL", "")
ESKIZ_PASSWORD = env("ESKIZ_PASSWORD", "")
ESKIZ_FROM = env("ESKIZ_FROM", "4546")


SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

if not DEBUG:
    # Testlarda test mijozi HTTP orqali so'rov yuboradi; HTTPS yo'naltirish
    # barcha javoblarni 301 ga aylantirib qo'ymasligi uchun o'chiriladi.
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True) and not _IS_TESTING
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

REDIS_URL = env("REDIS_URL", "")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "zenvio-local",
        }
    }

CELERY_BROKER_URL = REDIS_URL or "redis://localhost:6379/0"
CELERY_RESULT_BACKEND = REDIS_URL or "redis://localhost:6379/1"
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", True)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "expire-subscriptions": {
        "task": "apps.billing.tasks.expire_subscriptions",
        "schedule": 3600.0,
    },
    "refresh-instagram-tokens": {
        "task": "apps.channels.tasks.refresh_instagram_tokens",
        "schedule": 86400.0,
    },
    "cleanup-webhook-payloads": {
        "task": "apps.audit.tasks.cleanup_webhook_payloads",
        "schedule": 86400.0,
    },
}


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "60/min", "user": "300/min"},
}

# --- Zenvio sozlamalari -----------------------------------------------------
TOKEN_ENCRYPTION_KEY = env("TOKEN_ENCRYPTION_KEY", "")
AI_PROVIDER = env("AI_PROVIDER", "mock").strip().lower()
AI_TEST_MODE = env_bool("AI_TEST_MODE", DEBUG)
AI_MODEL = env("AI_MODEL", "mock-zenvio-1")
OPENAI_API_KEY = env("OPENAI_API_KEY", "")
if _IS_TESTING:
    AI_PROVIDER = "mock"
    AI_TEST_MODE = True
    AI_MODEL = "mock-zenvio-1"
    OPENAI_API_KEY = ""
OPENAI_BASE_URL = env("OPENAI_BASE_URL", "https://api.openai.com/v1")
AI_REQUEST_TIMEOUT = env_int("AI_REQUEST_TIMEOUT", 30)
AI_CONFIDENCE_THRESHOLD = float(env("AI_CONFIDENCE_THRESHOLD", "0.55"))
AI_DOC_MAX_CHARS = env_int("AI_DOC_MAX_CHARS", 3000)

# Model narxlari 1 million token uchun AI_PRICING_CURRENCY da beriladi.
# Production'da AI_MODEL_PRICING ni .env orqali aniq model narxlari bilan yangilang.
AI_MODEL_PRICING = env_json(
    "AI_MODEL_PRICING",
    {
        "gpt-4o-mini": {"input": "0.15", "output": "0.60"},
        "gpt-4o": {"input": "2.50", "output": "10.00"},
        "gpt-4.1-mini": {"input": "0.40", "output": "1.60"},
        "default": {"input": "2.50", "output": "10.00"},
    },
)
AI_PRICING_CURRENCY = env("AI_PRICING_CURRENCY", "USD")
AI_COST_CURRENCY = env("AI_COST_CURRENCY", "UZS")
USD_TO_UZS = env_decimal("USD_TO_UZS", "12600")
AI_PRICE_UNIT = env_int("AI_PRICE_UNIT", 1_000_000)

TELEGRAM_API_BASE = env("TELEGRAM_API_BASE", "https://api.telegram.org")
APP_BASE_URL = env("APP_BASE_URL", "http://localhost:8000")
META_APP_ID = env("META_APP_ID", "")
META_APP_SECRET = env("META_APP_SECRET", "")
META_WEBHOOK_VERIFY_TOKEN = env("META_WEBHOOK_VERIFY_TOKEN", "")
META_GRAPH_VERSION = env("META_GRAPH_VERSION", "v21.0")
META_REDIRECT_URI = env(
    "META_REDIRECT_URI",
    f"{APP_BASE_URL.rstrip('/')}/app/channels/instagram/oauth/callback/",
)
META_OAUTH_SCOPES = env_list(
    "META_OAUTH_SCOPES",
    "instagram_basic,instagram_manage_messages,pages_show_list,"
    "pages_manage_metadata,pages_read_engagement,business_management",
)

# Kompaniya va aloqa ma'lumotlari. Bo'sh qiymatlar shablonlarda ko'rsatilmaydi.
COMPANY_NAME = env("COMPANY_NAME", "")
COMPANY_ADDRESS = env("COMPANY_ADDRESS", "")
SUPPORT_EMAIL = env("SUPPORT_EMAIL", "")
SUPPORT_PHONE = env("SUPPORT_PHONE", "")
SUPPORT_TELEGRAM = env("SUPPORT_TELEGRAM", "")

# Qo'lda to'lov (Click/Payme ulanguncha): mijoz kartaga o'tkazadi, admin /studio/ da tasdiqlaydi.
PAYMENT_CARD_NUMBER = env("PAYMENT_CARD_NUMBER", "")
PAYMENT_CARD_HOLDER = env("PAYMENT_CARD_HOLDER", "")

DEFAULT_PLAN_SEED = env_bool("DEFAULT_PLAN_SEED", True)
MAX_WORKSPACES_PER_USER = env_int("MAX_WORKSPACES_PER_USER", 3)
WEBHOOK_PAYLOAD_RETENTION_DAYS = env_int("WEBHOOK_PAYLOAD_RETENTION_DAYS", 30)
TRUST_X_FORWARDED_FOR = env_bool("TRUST_X_FORWARDED_FOR", False)
SENTRY_DSN = env("SENTRY_DSN", "")
SENTRY_ENVIRONMENT = env("SENTRY_ENVIRONMENT", "production" if not DEBUG else "development")
SENTRY_TRACES_SAMPLE_RATE = float(env("SENTRY_TRACES_SAMPLE_RATE", "0.05"))

if SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            environment=SENTRY_ENVIRONMENT,
            integrations=[DjangoIntegration()],
            traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE,
            send_default_pii=False,
        )
    except ImportError:
        pass


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "{levelname} {asctime} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "zenvio": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
PAYMENT_WEBHOOK_SECRET = env("PAYMENT_WEBHOOK_SECRET", "")

# Click protokoli
CLICK_SECRET_KEY = env("CLICK_SECRET_KEY", "")
CLICK_SERVICE_ID = env("CLICK_SERVICE_ID", "")
CLICK_MERCHANT_ID = env("CLICK_MERCHANT_ID", "")

# Payme protokoli (JSON-RPC)
PAYME_MERCHANT_KEY = env("PAYME_MERCHANT_KEY", "")
PAYME_MERCHANT_ID = env("PAYME_MERCHANT_ID", "")
