# Configurar para leer archivo .env
import os

from config.settings.base import *  # noqa

from .base import env

os.environ.setdefault("DJANGO_READ_DOT_ENV_FILE", "True")

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = True
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = [
    "*",  # Para desarrollo
    "3.140.167.13",
    "*.oceanicunno.com",
    "oceanicunno.com",
    "localhost",
]

# CACHES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#caches
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "",
    }
}

# CHANNEL LAYERS (Django Channels para WebSockets)
# ------------------------------------------------------------------------------
# Para desarrollo local, usar Redis si está disponible, sino InMemoryChannelLayer
REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")
try:
    # Intentar usar Redis si está disponible
    redis_parts = REDIS_URL.replace("redis://", "").split("/")
    redis_host_port = redis_parts[0].split(":")
    redis_host = redis_host_port[0] if redis_host_port else "localhost"
    redis_port = int(redis_host_port[1]) if len(redis_host_port) > 1 else 6379

    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [(redis_host, redis_port)],
            },
        },
    }
except Exception:
    # Fallback a InMemoryChannelLayer para desarrollo sin Redis
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)

# django-debug-toolbar
# ------------------------------------------------------------------------------
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#prerequisites
INSTALLED_APPS += ["debug_toolbar"]  # noqa F405
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#middleware
MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]  # noqa F405
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#internal-ips
INTERNAL_IPS = ["127.0.0.1", "10.0.2.2"]
if env("USE_DOCKER") == "yes":
    import socket

    hostname, _, ips = socket.gethostbyname_ex(socket.gethostname())
    INTERNAL_IPS += [".".join(ip.split(".")[:-1] + ["1"]) for ip in ips]


def _show_debug_toolbar(request):
    # SQL panel still runs generate_stats on JSON APIs. Login bulk-creates
    # group permissions; sqlparse >= 0.5.5 then raises SQLParseError and the
    # successful view becomes HTTP 500.
    if request.path.startswith("/api/"):
        return False
    return DEBUG and request.META.get("REMOTE_ADDR") in INTERNAL_IPS


# https://django-debug-toolbar.readthedocs.io/en/latest/configuration.html
# #debug-toolbar-config
DEBUG_TOOLBAR_CONFIG = {
    "DISABLE_PANELS": ["debug_toolbar.panels.redirects.RedirectsPanel"],
    "SHOW_TEMPLATE_CONTEXT": True,
    "SHOW_TOOLBAR_CALLBACK": _show_debug_toolbar,
    "PRETTIFY_SQL": False,
}

# django-extensions
# ------------------------------------------------------------------------------
# https://django-extensions.readthedocs.io/en/latest/
# installation_instructions.html#configuration
INSTALLED_APPS += ["django_extensions"]  # noqa F405

# Your stuff...
# ------------------------------------------------------------------------------

ACCOUNT_EMAIL_VERIFICATION = "optional"


ORIGIN_IP191_8080 = "http://18.191.50.11:8080"
ORIGIN_IP191_8081 = "http://18.191.50.11:8081"
ORIGIN_IP3140 = "http://3.140.167.13"
ORIGIN_IP3140_4173 = "http://3.140.167.13:4173"
ORIGIN_IP3140_80 = "http://3.140.167.13:80"
ORIGIN_IP3140_8080 = "http://3.140.167.13:8080"
ORIGIN_IP3140_8081 = "http://3.140.167.13:8081"
ORIGIN_LAN_144 = "http://192.168.144.2"
ORIGIN_LOCALHOST = "http://localhost"
ORIGIN_LOCALHOST_5173 = "http://localhost:5173"
ORIGIN_LOCALHOST_80 = "http://localhost:80"
ORIGIN_LOCALHOST_8080 = "http://localhost:8080"
ORIGIN_LOCALHOST_8081 = "http://localhost:8081"
ORIGIN_OCEANIC_HTTP = "http://oceanicunno.com"
ORIGIN_OCEANIC_HTTPS = "https://oceanicunno.com"

CORS_ALLOWED_ORIGINS = [
    ORIGIN_LOCALHOST_8080,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_IP191_8080,
    ORIGIN_LOCALHOST_8081,
    ORIGIN_IP191_8081,
    ORIGIN_IP3140_4173,
    ORIGIN_IP3140_8080,
    ORIGIN_IP3140_8081,
    ORIGIN_IP3140_80,
    ORIGIN_IP3140,  # Frontend sin puerto
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_LAN_144,
    # Dominio principal (CORREGIDO sin 's' extra)
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
]

# Para subdominios usar regex (los wildcards no funcionan en CORS_ALLOWED_ORIGINS)
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
    r"^https://([a-zA-Z0-9-]+\.)*oceanicunno\.com$",
]

# ¡CRÍTICO! Para que las cookies funcionen
CORS_ALLOW_CREDENTIALS = True
CORS_ORIGIN_WHITELIST = [
    ORIGIN_LOCALHOST_8080,
    ORIGIN_IP191_8080,
    ORIGIN_LOCALHOST_8081,
    ORIGIN_IP191_8081,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_IP3140_4173,
    ORIGIN_IP3140_8080,
    ORIGIN_IP3140_8081,
    ORIGIN_IP3140_80,
    ORIGIN_LAN_144,
    ORIGIN_IP3140,  # Frontend sin puerto
    # Dominio principal (CORREGIDO sin 's' extra)
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
]
CSRF_TRUSTED_ORIGINS = [
    ORIGIN_LOCALHOST_8080,
    ORIGIN_IP191_8080,
    ORIGIN_LOCALHOST_8081,
    ORIGIN_IP191_8081,
    ORIGIN_LOCALHOST_5173,
    ORIGIN_IP3140_8080,
    ORIGIN_IP3140_8081,
    ORIGIN_IP3140_4173,
    ORIGIN_IP3140_80,
    ORIGIN_LAN_144,
    ORIGIN_LOCALHOST_80,
    ORIGIN_LOCALHOST,
    ORIGIN_IP3140,  # Frontend sin puerto
    # Dominio principal (CORREGIDO sin 's' extra)
    ORIGIN_OCEANIC_HTTP,
    ORIGIN_OCEANIC_HTTPS,
    # Para subdominios específicos agregar aquí individualmente si es necesario
    # "http://miempresa123.oceanicunno.com",
    # "http://clean20250724175448.oceanicunno.com",
]

# AWS Route53 Configuration
# ------------------------------------------------------------------------------
AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")
AWS_REGION = env("AWS_REGION", default="")
AWS_HOSTED_ZONE_ID = env("AWS_HOSTED_ZONE_ID", default="")
DOMAIN_NAME = env("DOMAIN_NAME", default="")
DEFAULT_IP_DESTINO = env("DEFAULT_IP_DESTINO", default="3.140.167.13")
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="")
CSRF_COOKIE_HTTPONLY = False
FACLATAM_SQS_REGION = env("FACLATAM_SQS_REGION", default="")
FACLATAM_SQS_REQUEST_QUEUE_URL = env("FACLATAM_SQS_REQUEST_QUEUE_URL", default="")
FACLATAM_SQS_CALLBACK_QUEUE_URL = env("FACLATAM_SQS_CALLBACK_QUEUE_URL", default="")
FACLATAM_SQS_DLQ_URL = env("FACLATAM_SQS_DLQ_URL", default="")

# DESHABILITAR CSRF PARA TESTING
CSRF_USE_SESSIONS = False
CSRF_COOKIE_SECURE = False
# Agregar middleware para deshabilitar CSRF en desarrollo
if "DISABLE_CSRF" in os.environ:
    MIDDLEWARE = [m for m in MIDDLEWARE if "csrf" not in m.lower()]

PASARELA_HOST = env("PASARELA_HOST", default="")
PASARELA_PORT = env("PASARELA_PORT", default="")
PASARELA_TOKEN = env("PASARELA_TOKEN", default="")

# Google Cloud Configuration
# ------------------------------------------------------------------------------
GOOGLE_APPLICATION_CREDENTIALS = env(
    "GOOGLE_APPLICATION_CREDENTIALS",
    default="",
)

# Solo provisionar acceso global en BDs tenant alcanzables
# desde este stack (no RDS remoto).
PROVISION_GLOBAL_SOLO_BD_LOCAL = env.bool(
    "PROVISION_GLOBAL_SOLO_BD_LOCAL", default=True
)
