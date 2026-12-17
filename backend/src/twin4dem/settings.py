"""
Django settings for twin4dem project.
"""

from datetime import timedelta
import os
from pathlib import Path

from django_vite import DjangoViteConfig
from twin4dem.auth.policy import normalize_allowed_email_domains
from twin4dem.config import build_redis_url
from twin4dem.config import parse_bool_env
from twin4dem.config import parse_csv_env
from twin4dem.config import parse_path_env

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent
_DEV_INSECURE_SECRET_KEY = (
    "django-insecure-5v5lw%466qj#e3v^1qw49j7e0kmszoxxk#!o1)_bxon@bhuarh"
)
SECRET_KEY = os.getenv("TWIN4DEM_BACKEND_SECRET_KEY") or _DEV_INSECURE_SECRET_KEY
DEBUG = parse_bool_env("TWIN4DEM_BACKEND_DEBUG", default=False)

CSRF_TRUSTED_ORIGINS = parse_csv_env(
    "TWIN4DEM_BACKEND_CSRF_TRUSTED_ORIGINS",
    fallback=("http://localhost:8000",),
)
ALLOWED_HOSTS = parse_csv_env(
    "TWIN4DEM_BACKEND_ALLOWED_HOSTS",
    fallback=("localhost", "127.0.0.1"),
)

SECURE_PROXY_SSL = parse_bool_env("TWIN4DEM_BACKEND_SECURE_PROXY", default=False)
if SECURE_PROXY_SSL:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Application definition
INSTALLED_APPS = [
    "daphne",
    "servestatic",
    "django.contrib.postgres",
    "twin4dem.apps.Twin4DemAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.microsoft",
    "rest_framework",
    "sass_processor",
    "django_vite",
    "common",
    "api",
    "web",
    "simulator",
]
SITE_ID = 1
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "servestatic.middleware.ServeStaticMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "common.middleware.CurrentSettingsMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]
ROOT_URLCONF = "twin4dem.urls"
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "twin4dem" / "templates"],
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
WSGI_APPLICATION = "twin4dem.wsgi.application"
ASGI_APPLICATION = "twin4dem.asgi.application"
ADAPTER_FACTORY = "simulator.db.DbAdapters"
SIMULATION_PERSISTENCE_BACKEND = "simulator.persistence.DjangoSimulationPersistence"
STEP_TIMESTAMP_GENERATOR = "simulator.timestamps.FixedDeltaTimestampGenerator"
STEP_TIME_DELTA = timedelta(days=90)
TIME_FRAME_LOOKUP_STRATEGY = "simulator.timeframes.MostRecentPastTimeFrameLookup"
TIME_FRAME_SUBJECT_LOOKUP_STRATEGY = "simulator.timeframes.MostRecentPastSubjectLookup"
AUTO_SEED = parse_bool_env("TWIN4DEM_BACKEND_AUTO_SEED", default=False)
AUTO_SEED_FIXTURE_PATH = parse_path_env(
    "TWIN4DEM_BACKEND_FIXTURE_PATH",
    fallback=BASE_DIR / "common" / "fixtures" / "baseline.json.gz",
)

# API
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "LIST_SERIALIZER_ERRORS_AS_DICT": False,
}

# Database
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("TWIN4DEM_BACKEND_DB_NAME", "twin4dem"),
        "USER": os.getenv("TWIN4DEM_BACKEND_DB_USER", "twin4dem"),
        "PASSWORD": os.getenv("TWIN4DEM_BACKEND_DB_PASS", "twin4dem"),
        "HOST": os.getenv("TWIN4DEM_BACKEND_DB_HOST", "localhost"),
        "PORT": int(os.getenv("TWIN4DEM_BACKEND_DB_PORT", 5432)),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Authentication
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "optional"
ACCOUNT_DEFAULT_HTTP_PROTOCOL = os.getenv(
    "TWIN4DEM_BACKEND_HTTP_PROTOCOL",
    "https" if SECURE_PROXY_SSL else "http",
)
ACCOUNT_ALLOWED_EMAIL_DOMAINS = normalize_allowed_email_domains(
    os.getenv("TWIN4DEM_ALLOWED_EMAIL_DOMAINS", "").split(",")
)
ACCOUNT_ADAPTER = "twin4dem.auth.adapters.DomainRestrictedAccountAdapter"
SOCIALACCOUNT_ADAPTER = "twin4dem.auth.adapters.DomainRestrictedSocialAccountAdapter"

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR.parent.parent / "assets"
FRONTEND_ROOT = STATIC_ROOT / "frontend"
STATICFILES_DIRS = [FRONTEND_ROOT, STATIC_ROOT / "scss", STATIC_ROOT / "css"]
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    "sass_processor.finders.CssFinder",
]
SASS_PROCESSOR_ROOT = STATIC_ROOT / "scss"

# Vite
VITE_DEV_MODE = parse_bool_env("TWIN4DEM_BACKEND_VITE_DEV_MODE", default=True)
DJANGO_VITE = {
    "default": DjangoViteConfig(
        dev_mode=VITE_DEV_MODE,
        dev_server_port=3000,
        manifest_path=FRONTEND_ROOT / ".vite" / "manifest.json",
    )
}

# Redis
REDIS_HOST = os.getenv("TWIN4DEM_BACKEND_REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("TWIN4DEM_BACKEND_REDIS_PORT", 6379))
REDIS_PASS = os.getenv("TWIN4DEM_BACKEND_REDIS_PASS", "")
REDIS_SCHEME = os.getenv("TWIN4DEM_BACKEND_REDIS_SCHEME", "redis")
REDIS_BASE_URL = build_redis_url(
    REDIS_HOST, REDIS_PORT, password=REDIS_PASS, scheme=REDIS_SCHEME
)

# Channels
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [
                {
                    "address": build_redis_url(
                        REDIS_HOST,
                        REDIS_PORT,
                        password=REDIS_PASS,
                        db=0,
                        scheme=REDIS_SCHEME,
                    ),
                    "socket_timeout": None,
                }
            ],
        },
    },
}

# Celery
CELERY_BROKER_URL = build_redis_url(
    REDIS_HOST, REDIS_PORT, password=REDIS_PASS, db=1, scheme=REDIS_SCHEME
)
CELERY_RESULT_BACKEND = build_redis_url(
    REDIS_HOST, REDIS_PORT, password=REDIS_PASS, db=2, scheme=REDIS_SCHEME
)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_RESULT_EXPIRES = int(os.getenv("TWIN4DEM_BACKEND_CELERY_RESULT_EXPIRES", 86400))

# Logging
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "timestamped": {"format": "{asctime} {levelname} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "timestamped"},
    },
    "loggers": {
        "common": {"handlers": ["console"], "level": "INFO"},
    },
}
