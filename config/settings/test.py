"""
With these settings, tests run faster.
"""

import os
import sys
from copy import deepcopy

from .base import *  # noqa
from .base import DATABASES, MIDDLEWARE, env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key


os.environ.setdefault("DJANGO_READ_DOT_ENV_FILE", "True")

# Flag para identificar entorno de testing
TESTING = True

# Evita llenar ``core_servererrorlog`` en cada prueba que fuerce 500
SERVER_ERROR_LOG_ENABLED = False

SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="tFPjPbUBmcP7cWjpTvGO34hpn2X856Bl88JPGqsYuRkrqs3J98Vdax9J6WFVLVVQ",
)
# FERNET_KEY: heredar de base.py (clave real de producción). No sobreescribir aquí:
# un default distinto rompe el login en testing.yml si el .env del servidor no trae FERNET_KEY.
# https://docs.djangoproject.com/en/dev/ref/settings/#test-runner
TEST_RUNNER = "django.test.runner.DiscoverRunner"

# Solo pytest: espejo admin_db evita DatabaseOperationForbidden en CI.
# El servidor (testing.yml) debe usar AdminDbService + ADMIN_DATABASE_URL del .env.
if "pytest" in sys.modules:
    DATABASE_ROUTERS = ["ewoa.core.testing_router.TestingDynamicDatabaseRouter"]

    _default_db = DATABASES.get("default")
    if _default_db is not None and "admin_db" not in DATABASES:
        DATABASES["admin_db"] = deepcopy(_default_db)
        DATABASES["admin_db"]["TEST"] = {"MIRROR": "default"}
        DATABASES["admin_db"]["ATOMIC_REQUESTS"] = False

# Perfil de optimizaciones locales para login/redis/cookies.
# False = comportamiento servidor; True = mitigaciones de desarrollo local.
ERP_LOGIN_LOCAL_SPEEDUPS = env.bool("ERP_LOGIN_LOCAL_SPEEDUPS", default=False)

# provision_usuario_acceso_global: en stack testing.local solo BDs tenant locales.
PROVISION_GLOBAL_SOLO_BD_LOCAL = env.bool(
    "PROVISION_GLOBAL_SOLO_BD_LOCAL", default=True
)

# Flags de login
LOGIN_SYNC_USER_TO_COMPANY_DB = env.bool(
    "LOGIN_SYNC_USER_TO_COMPANY_DB", default=(not ERP_LOGIN_LOCAL_SPEEDUPS)
)
LOGIN_CLEAR_OTHER_SESSIONS = env.bool(
    "LOGIN_CLEAR_OTHER_SESSIONS", default=(not ERP_LOGIN_LOCAL_SPEEDUPS)
)
LOGIN_MAX_SESSIONS_SCAN = env.int(
    "LOGIN_MAX_SESSIONS_SCAN", default=(2000 if ERP_LOGIN_LOCAL_SPEEDUPS else 20000)
)
LOGIN_COMPANIES_API_TIMEOUT_SECONDS = env.int(
    "LOGIN_COMPANIES_API_TIMEOUT_SECONDS",
    default=(3 if ERP_LOGIN_LOCAL_SPEEDUPS else 10),
)

# CACHES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#caches
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://redis:6379/0"),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,
            "SOCKET_CONNECT_TIMEOUT": 1 if ERP_LOGIN_LOCAL_SPEEDUPS else 30,
            "SOCKET_TIMEOUT": 1 if ERP_LOGIN_LOCAL_SPEEDUPS else 30,
        },
    }
}

# CHANNEL LAYERS (Django Channels para WebSockets)
# ------------------------------------------------------------------------------
# CHANNEL LAYERS (Django Channels para WebSockets)
# ------------------------------------------------------------------------------
CHANNEL_LAYER_BACKEND = env("CHANNEL_LAYER_BACKEND", default="auto").strip().lower()
REDIS_URL_FOR_CHANNELS = env("REDIS_URL", default="redis://redis:6379/0")
REDIS_EVENTS_URL = env("REDIS_EVENTS_URL", default="redis://redis:6379/2")

if CHANNEL_LAYER_BACKEND == "memory" or (
    CHANNEL_LAYER_BACKEND == "auto" and ERP_LOGIN_LOCAL_SPEEDUPS
):
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }
else:
    redis_parts = REDIS_URL_FOR_CHANNELS.replace("redis://", "").split("/")
    redis_host_port = redis_parts[0].split(":")
    redis_host = redis_host_port[0] if redis_host_port else "redis"
    redis_port = int(redis_host_port[1]) if len(redis_host_port) > 1 else 6379
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [(redis_host, redis_port)],
                "capacity": 1500,
                "expiry": 10 if ERP_LOGIN_LOCAL_SPEEDUPS else 60,
            },
        },
    }

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# TEMPLATES
# ------------------------------------------------------------------------------
TEMPLATES[-1]["OPTIONS"]["loaders"] = [  # type: ignore[index] # noqa F405
    (
        "django.template.loaders.cached.Loader",
        [
            "django.template.loaders.filesystem.Loader",
            "django.template.loaders.app_directories.Loader",
        ],
    )
]

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Your stuff...
# ------------------------------------------------------------------------------

# CORS & CSRF CONFIGURATION FOR TESTING
# ------------------------------------------------------------------------------
ALLOWED_HOSTS = [
    "*",  # Para testing
    "3.140.167.13",
    ".pymesoftware.co",
    "pymesoftware.co",
    "testing.pymesoftware.co",
    "*.oceanicunno.com",
    "oceanicunno.com",
    "localhost",
    "http://localhost:80",
    "http://localhost",
    "apiV2.oceanicunno.com",  # Host del balanceador (sin http:// ni /)
]

CORS_ALLOWED_ORIGINS = [
    "http://localhost:80",
    "http://localhost",
    "http://localhost:8080",
    "http://localhost:5173",
    "http://3.140.167.13:4173",
    "http://3.140.167.13:8080",
    "http://3.140.167.13:8081",
    "http://3.140.167.13:80",
    "http://3.140.167.13",  # Frontend sin puerto
    # Dominio principal (CORREGIDO sin 's' extra)
    "http://oceanicunno.com",
    "https://oceanicunno.com",
    "http://testing.pymesoftware.co",
    "https://testing.pymesoftware.co",
    "https://erp.pymesoftware.co",
]

# Para subdominios usar regex
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://([a-zA-Z0-9-]+\.)*pymesoftware\.co(:\d+)?$",
    r"^https://([a-zA-Z0-9-]+\.)*pymesoftware\.co(:\d+)?$",
    r"^http://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
    r"^https://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
]

# ¡CRÍTICO! Para que las cookies funcionen
CORS_ALLOW_CREDENTIALS = True

# Preflight POST login: Content-Type + X-CSRFToken (axios http-common.ts)
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (
    *default_headers,
    "x-csrftoken",
    "x-csrf-token",
    "cache-control",
    "pragma",
)

CORS_ORIGIN_WHITELIST = [
    "http://localhost:80",
    "http://localhost",
    "http://localhost:8080",
    "http://localhost:8081",
    "http://localhost:5173",
    "http://3.140.167.13:4173",
    "http://3.140.167.13:8080",
    "http://3.140.167.13:8081",
    "http://3.140.167.13:80",
    "http://3.140.167.13",  # Frontend sin puerto
    # Dominio principal (CORREGIDO sin 's' extra)
    "http://oceanicunno.com",
    "https://oceanicunno.com",
    "http://testing.pymesoftware.co",
    "https://testing.pymesoftware.co",
]

# Para testing: Lista básica + lógica permisiva en el middleware
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:8080",
    "http://localhost:8081",
    "http://localhost:5173",
    "http://localhost:80",
    "http://localhost",
    "http://3.140.167.13:8080",
    "http://3.140.167.13:8081",
    "http://3.140.167.13:4173",
    "http://3.140.167.13:80",
    "http://3.140.167.13",
    "https://3.140.167.13",
    "http://oceanicunno.com",
    "https://oceanicunno.com",
    "http://apiV2.oceanicunno.com",
    "https://apiV2.oceanicunno.com",
    "http://admin.oceanicunno.com",
    "https://admin.oceanicunno.com",
    "http://app.oceanicunno.com",
    "https://app.oceanicunno.com",
    "http://testing.pymesoftware.co",
    "https://testing.pymesoftware.co",
]

# SOLUCIÓN PARA SUBDOMINIOS DINÁMICOS:
# Django verifica CSRF_TRUSTED_ORIGINS, pero con estas configuraciones
# las cookies funcionarán entre cualquier subdominio

CSRF_COOKIE_HTTPONLY = False

# CONFIGURACIÓN ULTRA PERMISIVA PARA TESTING
# IMPORTANTE: Para apiV2/balanceador hay que usar UNA sola cookie en .oceanicunno.com,
# si no el navegador puede tener dos (ej. .oceanicunno.com y apiv2.oceanicunno.com) y dar 401.
# En el backend detrás del balanceador (apiV2) definir USE_PRODUCTION_DOMAIN=true.
import os

if os.getenv("USE_PRODUCTION_DOMAIN", "false").lower() == "true":
    # Detrás de ALB/nginx: Django recibe HTTP; debe confiar en X-Forwarded-Proto para
    # marcar la petición como segura y emitir cookies Secure correctamente.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # Domain lo fija DynamicSessionCookieDomainMiddleware (.pymesoftware.co / .oceanicunno.com)
    SESSION_COOKIE_DOMAIN = None
    CSRF_COOKIE_DOMAIN = None
    SESSION_COOKIE_SAMESITE = "None"
    CSRF_COOKIE_SAMESITE = "None"
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_NAME = "sessionid_testing"
else:
    SESSION_COOKIE_DOMAIN = None
    CSRF_COOKIE_DOMAIN = None
    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
    if env.bool("LOGIN_ISOLATED_SESSION_COOKIES", default=ERP_LOGIN_LOCAL_SPEEDUPS):
        SESSION_COOKIE_NAME = "sessionid_local_test"
        CSRF_COOKIE_NAME = "csrftoken_local_test"

# Escudo contra escáneres/bots (testing expuesto a internet)
SCANNER_SHIELD_ENABLED = env.bool("SCANNER_SHIELD_ENABLED", default=True)
SCANNER_SHIELD_LOG_DROPS = env.bool("SCANNER_SHIELD_LOG_DROPS", default=False)

# MIDDLEWARE PERSONALIZADO PARA SUBDOMINIOS DINÁMICOS
# Scanner shield primero: evita sesión, tenant DB y logs por cada 404 de bots.
MIDDLEWARE = [
    "ewoa.core.scanner_shield_middleware.ScannerShieldMiddleware",
    "config.middleware2.DynamicSessionCookieDomainMiddleware",
    "config.middleware2.DynamicCSRFMiddleware2",
] + [
    m
    for m in MIDDLEWARE
    if m
    not in (
        "config.middleware.DynamicCSRFMiddleware",
        "config.middleware2.DynamicCSRFMiddleware2",
        "config.middleware2.DynamicSessionCookieDomainMiddleware",
    )
]

# AWS Route53 Configuration
# ------------------------------------------------------------------------------

AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="") or os.getenv(
    "AWS_ACCESS_KEY_ID", ""
)
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="") or os.getenv(
    "AWS_SECRET_ACCESS_KEY", ""
)
AWS_REGION = env("AWS_REGION", default="") or os.getenv("AWS_REGION", "")
AWS_HOSTED_ZONE_ID = env("AWS_HOSTED_ZONE_ID", default="") or os.getenv(
    "AWS_HOSTED_ZONE_ID", ""
)
DOMAIN_NAME = env("DOMAIN_NAME", default="") or os.getenv("DOMAIN_NAME", "")
DEFAULT_IP_DESTINO = env("DEFAULT_IP_DESTINO", default="3.140.167.13") or os.getenv(
    "DEFAULT_IP_DESTINO", "3.140.167.13"
)
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="") or os.getenv(
    "AWS_STORAGE_BUCKET_NAME", ""
)

FACLATAM_SQS_REGION = env("FACLATAM_SQS_REGION", default="")
FACLATAM_SQS_REQUEST_QUEUE_URL = env("FACLATAM_SQS_REQUEST_QUEUE_URL", default="")
FACLATAM_SQS_CALLBACK_QUEUE_URL = env("FACLATAM_SQS_CALLBACK_QUEUE_URL", default="")
FACLATAM_SQS_DLQ_URL = env("FACLATAM_SQS_DLQ_URL", default="")

PASARELA_HOST = env("PASARELA_HOST", default="")
PASARELA_PORT = env("PASARELA_PORT", default="")
PASARELA_TOKEN = env("PASARELA_TOKEN", default="")

GOOGLE_APPLICATION_CREDENTIALS = env(
    "GOOGLE_APPLICATION_CREDENTIALS",
    default="",
)

# Menos ruido: los 404 de bots no saturan consola ni I/O de logging.
LOGGING["loggers"]["django.request"] = {
    "level": "ERROR",
    "handlers": ["console"],
    "propagate": False,
}
