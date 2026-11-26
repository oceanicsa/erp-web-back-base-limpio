"""
Settings del stack ``operaciones.yml`` (API operaciones / CDN).

Igual que ``config.settings.test2`` pero con dominio **operaciones.pymesoftware.co**,
puerto **8085**, Redis db **2**, cookies de sesión propias y ``config.middleware2``.
"""

import os

from .base import *  # noqa
from .base import MIDDLEWARE, env

# GENERAL
# ------------------------------------------------------------------------------
os.environ.setdefault("DJANGO_READ_DOT_ENV_FILE", "True")

TESTING = True
OPERACIONES = True

SERVER_ERROR_LOG_ENABLED = False

SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="tFPjPbUBmcP7cWjpTvGO34hpn2X856Bl88JPGqsYuRkrqs3J98Vdax9J6WFVLVVQ",
)
TEST_RUNNER = "django.test.runner.DiscoverRunner"

ERP_LOGIN_LOCAL_SPEEDUPS = env.bool("ERP_LOGIN_LOCAL_SPEEDUPS", default=False)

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
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://redis:6379/2"),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,
            "SOCKET_CONNECT_TIMEOUT": 1 if ERP_LOGIN_LOCAL_SPEEDUPS else 30,
            "SOCKET_TIMEOUT": 1 if ERP_LOGIN_LOCAL_SPEEDUPS else 30,
        },
    }
}

CHANNEL_LAYER_BACKEND = env("CHANNEL_LAYER_BACKEND", default="auto").strip().lower()
REDIS_URL_FOR_CHANNELS = env("REDIS_URL", default="redis://redis:6379/2")
REDIS_EVENTS_URL = env("REDIS_EVENTS_URL", default="redis://redis:6379/3")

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

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

TEMPLATES[-1]["OPTIONS"]["loaders"] = [  # type: ignore[index] # noqa F405
    (
        "django.template.loaders.cached.Loader",
        [
            "django.template.loaders.filesystem.Loader",
            "django.template.loaders.app_directories.Loader",
        ],
    )
]

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

ORIGIN_ERP_PYME = "https://erp.pymesoftware.co"
ORIGIN_IP = "http://18.221.235.122"
ORIGIN_IP_4173 = "http://18.221.235.122:4173"
ORIGIN_IP_80 = "http://18.221.235.122:80"
ORIGIN_IP_8080 = "http://18.221.235.122:8080"
ORIGIN_IP_8081 = "http://18.221.235.122:8081"
ORIGIN_IP_8085 = "http://18.221.235.122:8085"
ORIGIN_LOCALHOST = "http://localhost"
ORIGIN_LOCALHOST_5173 = "http://localhost:5173"
ORIGIN_LOCALHOST_80 = "http://localhost:80"
ORIGIN_LOCALHOST_8080 = "http://localhost:8080"
ORIGIN_LOCALHOST_8085 = "http://localhost:8085"
ORIGIN_OCEANIC_HTTP = "http://oceanicunno.com"
ORIGIN_OCEANIC_HTTPS = "https://oceanicunno.com"
ORIGIN_OPS_OCEANIC = "https://operaciones.oceanicunno.com"
ORIGIN_OPS_PYME = "https://operaciones.pymesoftware.co"
ORIGIN_PYME_HTTP = "http://pymesoftware.co"
ORIGIN_PYME_HTTPS = "https://pymesoftware.co"
ORIGIN_TESTING_HTTP = "http://testing.oceanicunno.com"
ORIGIN_TESTING_HTTPS = "https://testing.oceanicunno.com"
ORIGIN_TEST_HTTP = "http://test.oceanicunno.com"
ORIGIN_TEST_HTTPS = "https://test.oceanicunno.com"

# CORS & CSRF — operaciones.pymesoftware.co (API) + front CDN/test oceanicunno.com
# ------------------------------------------------------------------------------
ALLOWED_HOSTS = [
    "*",
    "18.221.235.122",
    ".pymesoftware.co",
    "pymesoftware.co",
    ".oceanicunno.com",
    "oceanicunno.com",
    "localhost",
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    "operaciones.pymesoftware.co",
    "operaciones.oceanicunno.com",
]

CORS_ALLOWED_ORIGINS = [
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_LOCALHOST_8080,
    ORIGIN_LOCALHOST_8085,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_IP_4173,
    ORIGIN_IP_8080,
    ORIGIN_IP_8085,
    ORIGIN_IP_8081,
    ORIGIN_IP_80,
    ORIGIN_IP,
    ORIGIN_PYME_HTTP,
    ORIGIN_PYME_HTTPS,
    "http://operaciones.pymesoftware.co",
    ORIGIN_OPS_PYME,
    ORIGIN_OPS_OCEANIC,
    ORIGIN_ERP_PYME,
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
    ORIGIN_TEST_HTTP,
    ORIGIN_TEST_HTTPS,
    ORIGIN_TESTING_HTTP,
    ORIGIN_TESTING_HTTPS,
]

CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://([a-zA-Z0-9-]+\.)*pymesoftware\.co$",
    r"^https://([a-zA-Z0-9-]+\.)*pymesoftware\.co$",
    r"^http://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
    r"^https://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
]

CORS_ALLOW_CREDENTIALS = True

from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (
    *default_headers,
    "x-csrftoken",
    "x-csrf-token",
    "x-erp-service-token",
    "cache-control",
    "pragma",
)

# Proxy /api-admin/* → admin-back (centro pagos desde testing.oceanicunno.com HTTPS)
ADMIN_BACK_PROXY_ENABLED = True

CORS_ORIGIN_WHITELIST = [
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_LOCALHOST_8080,
    "http://localhost:8081",
    ORIGIN_LOCALHOST_8085,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_IP_4173,
    ORIGIN_IP_8080,
    ORIGIN_IP_8085,
    ORIGIN_IP_8081,
    ORIGIN_IP_80,
    ORIGIN_IP,
    ORIGIN_PYME_HTTP,
    ORIGIN_PYME_HTTPS,
    ORIGIN_OPS_PYME,
    ORIGIN_OPS_OCEANIC,
    ORIGIN_ERP_PYME,
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
    ORIGIN_TEST_HTTP,
    ORIGIN_TEST_HTTPS,
    ORIGIN_TESTING_HTTP,
    ORIGIN_TESTING_HTTPS,
]

CSRF_TRUSTED_ORIGINS = [
    ORIGIN_LOCALHOST_8080,
    "http://localhost:8081",
    ORIGIN_LOCALHOST_8085,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_IP_8080,
    ORIGIN_IP_8081,
    ORIGIN_IP_8085,
    ORIGIN_IP_4173,
    ORIGIN_IP_80,
    ORIGIN_IP,
    "https://18.221.235.122",
    ORIGIN_PYME_HTTP,
    ORIGIN_PYME_HTTPS,
    "http://operaciones.pymesoftware.co",
    ORIGIN_OPS_PYME,
    ORIGIN_OPS_OCEANIC,
    ORIGIN_ERP_PYME,
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
    ORIGIN_TEST_HTTP,
    ORIGIN_TEST_HTTPS,
    ORIGIN_TESTING_HTTP,
    ORIGIN_TESTING_HTTPS,
]

CSRF_COOKIE_HTTPONLY = False

# USE_PRODUCTION_DOMAIN=true → cookies Secure + SameSite=None (HTTPS / CDN).
# Front testing.oceanicunno.com debe llamar operaciones.oceanicunno.com (mismo eTLD+1).
# DynamicSessionCookieDomainMiddleware fija Domain=.oceanicunno.com o .pymesoftware.co
# según el Host del API.
_use_production_domain = os.getenv("USE_PRODUCTION_DOMAIN", "false").lower() == "true"

if _use_production_domain:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_DOMAIN = None
    CSRF_COOKIE_DOMAIN = None
    SESSION_COOKIE_SAMESITE = "None"
    CSRF_COOKIE_SAMESITE = "None"
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Aislada de testing_2 (sessionid) y testing (8085).
    SESSION_COOKIE_NAME = "sessionid_operaciones"
else:
    SESSION_COOKIE_DOMAIN = None
    CSRF_COOKIE_DOMAIN = None
    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
    SESSION_COOKIE_NAME = "sessionid_local_operaciones"

SCANNER_SHIELD_ENABLED = env.bool("SCANNER_SHIELD_ENABLED", default=True)
SCANNER_SHIELD_LOG_DROPS = env.bool("SCANNER_SHIELD_LOG_DROPS", default=False)

MIDDLEWARE = [
    "ewoa.core.scanner_shield_middleware.ScannerShieldMiddleware",
    "config.middleware2.DynamicSessionCookieDomainMiddleware",
    "config.middleware2.DynamicCSRFMiddleware2",
] + [
    m
    for m in MIDDLEWARE
    if m
    not in (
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
DEFAULT_IP_DESTINO = env("DEFAULT_IP_DESTINO", default="18.221.235.122") or os.getenv(
    "DEFAULT_IP_DESTINO", "18.221.235.122"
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

LOGGING["loggers"]["django.request"] = {
    "level": "ERROR",
    "handlers": ["console"],
    "propagate": False,
}
