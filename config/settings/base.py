"""
Base settings to build other settings files upon.
"""

import os
from pathlib import Path

import environ

ROOT_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
APPS_DIR = ROOT_DIR / "ewoa"
env = environ.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=False)
if READ_DOT_ENV_FILE:
    # OS environment variables take precedence over variables from .env
    env.read_env(str(ROOT_DIR / ".env"))

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = env.bool("DJANGO_DEBUG", False)
# En respuestas 500 (SYS_500), incluir ``error_tecnico`` si DEBUG, staff o env True.
API_EXPOSE_TECHNICAL_ERRORS = env.bool("API_EXPOSE_TECHNICAL_ERRORS", False)
# Local time zone. Choices are
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# though not all of them may be available with every OS.
# In Windows, this must be set to your system time zone.
TIME_ZONE = "America/Bogota"
# https://docs.djangoproject.com/en/dev/ref/settings/#language-code
LANGUAGE_CODE = "es"
LANGUAGES = [
    ("es", "Spanish"),
    ("en", "English"),
]
# https://docs.djangoproject.com/en/dev/ref/settings/#site-id
SITE_ID = 1
# https://docs.djangoproject.com/en/dev/ref/settings/#use-i18n
USE_I18N = True
# https://docs.djangoproject.com/en/dev/ref/settings/#use-l10n
# USE_L10N = True
# https://docs.djangoproject.com/en/dev/ref/settings/#use-tz
USE_TZ = True
# https://docs.djangoproject.com/en/dev/ref/settings/#locale-paths
LOCALE_PATHS = [str(ROOT_DIR / "locale")]
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# On-prem / base limpia (un solo PostgreSQL; sin admin-back obligatorio)
# ------------------------------------------------------------------------------
ERP_SINGLE_TENANT = env.bool("ERP_SINGLE_TENANT", default=True)
ERP_FACTURACION_ELECTRONICA_ENABLED = env.bool(
    "ERP_FACTURACION_ELECTRONICA_ENABLED", default=False
)
ERP_ADMIN_INTEGRATION_ENABLED = env.bool(
    "ERP_ADMIN_INTEGRATION_ENABLED", default=False
)

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
# Si está definido ADMIN_DATABASE_URL (o ADMIN_POSTGRES_*), se usa la BD del admin
# como "default" solo para login y core; el router envía el resto a la BD de empresa.
_admin_db_url = os.environ.get("ADMIN_DATABASE_URL")
if ERP_SINGLE_TENANT:
    DATABASES = {"default": env.db("DATABASE_URL")}
elif _admin_db_url:
    DATABASES = {"default": env.db("ADMIN_DATABASE_URL")}
elif os.environ.get("ADMIN_POSTGRES_HOST"):
    # Construir config desde variables ADMIN_POSTGRES_* (misma BD que el admin)
    _default_opts = {}
    if os.environ.get("ADMIN_POSTGRES_HOST", "").endswith(".rds.amazonaws.com"):
        _default_opts["sslmode"] = "require"
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("ADMIN_POSTGRES_DB", "ewoa_test"),
            "USER": os.environ.get(
                "ADMIN_POSTGRES_USER", os.environ.get("POSTGRES_USER", "")
            ),
            "PASSWORD": os.environ.get(
                "ADMIN_POSTGRES_PASSWORD", os.environ.get("POSTGRES_PASSWORD", "")
            ),
            "HOST": os.environ.get("ADMIN_POSTGRES_HOST"),
            "PORT": os.environ.get("ADMIN_POSTGRES_PORT", "5432"),
            **({"OPTIONS": _default_opts} if _default_opts else {}),
        }
    }
else:
    DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DATABASES["default"]["ENGINE"] = "django.db.backends.postgresql"
# Con PgBouncer usar 0 para no retener conexiones y evitar agotar slots en Postgres
_conn_max_age = os.environ.get("CONN_MAX_AGE")
if _conn_max_age is not None:
    DATABASES["default"]["CONN_MAX_AGE"] = int(_conn_max_age)
elif os.environ.get("ADMIN_POSTGRES_HOST") == "pgbouncer":
    DATABASES["default"]["CONN_MAX_AGE"] = 0
else:
    DATABASES["default"]["CONN_MAX_AGE"] = 60
CONN_MAX_AGE = DATABASES["default"]["CONN_MAX_AGE"]

# True cuando "default" es la BD del admin (login): no tiene tablas ERP como log_evento.
# No escribimos logs de acceso en login/logout para no depender de esa tabla.
if ERP_SINGLE_TENANT:
    ADMIN_DB_AS_DEFAULT = False
else:
    ADMIN_DB_AS_DEFAULT = bool(_admin_db_url or os.environ.get("ADMIN_POSTGRES_HOST"))

# Host y puerto fijos para las BDs de empresa (por empresa/suscriptor).
# Si se definen, se usan para todas las conexiones a BDs de empresa en lugar de
# empresa.bd_host / bd_port (útil en Docker si el host guardado no resuelve).
COMPANY_DB_HOST = os.environ.get("COMPANY_DB_HOST", "").strip() or None
COMPANY_DB_PORT = os.environ.get("COMPANY_DB_PORT", "").strip() or None

# provision_usuario_acceso_global: solo empresas cuya BD tenant conecta aquí.
PROVISION_GLOBAL_SOLO_BD_LOCAL = env.bool(
    "PROVISION_GLOBAL_SOLO_BD_LOCAL", default=False
)

# DATABASE ROUTERS
# ------------------------------------------------------------------------------
DATABASE_ROUTERS = ["ewoa.core.routers.DynamicDatabaseRouter"]

# Errores no manejados → ``core_servererrorlog``. Migración en **erp-web-admin-back**
# en BD admin; el ERP escribe en el alias indicado (``default`` con ADMIN_POSTGRES_*).
SERVER_ERROR_LOG_ENABLED = env.bool("SERVER_ERROR_LOG_ENABLED", default=True)
SERVER_ERROR_LOG_MAX_TRACEBACK = env.int(
    "SERVER_ERROR_LOG_MAX_TRACEBACK", default=50000
)
SERVER_ERROR_LOG_DATABASE = env("SERVER_ERROR_LOG_DATABASE", default="default")

# URLS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#root-urlconf
ROOT_URLCONF = "config.urls"
# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"
# https://docs.djangoproject.com/en/dev/ref/settings/#asgi-application
ASGI_APPLICATION = "config.asgi.application"

# APPS
# ------------------------------------------------------------------------------
BEFORE_DJANGO_APPS = []


DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # Handy template tags
    "django.forms",
]
THIRD_PARTY_APPS = [
    # "constance.backends.database",
    "constance",
    "grappelli.dashboard",
    "grappelli",
    "django.contrib.admin",  # Declared here because grappelli needs to be before
    "crispy_forms",
    "crispy_bootstrap4",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "rest_framework",
    "rest_framework.authtoken",
    "phonenumber_field",
    "corsheaders",
    "django_filters",
    "channels",  # Django Channels para WebSockets
]

LOCAL_APPS = [
    "ewoa.audit.apps.AuditConfig",
    "ewoa.calendario_tributario.apps.CalendarioTributarioConfig",
    "ewoa.users.apps.UsersConfig",
    "ewoa.core.apps.EwoaCoreConfig",
    "ewoa.common.apps.EwoaCommonConfig",
    "ewoa.importer.apps.ImporterConfig",
    "ewoa.inventory.apps.InventoryConfig",
    "ewoa.pos.apps.PosConfig",
    "ewoa.pos_qr.apps.PosQrConfig",
    "ewoa.facturacion_qr.apps.FacturacionQrConfig",
    "ewoa.cxc.apps.CxcConfig",
    "ewoa.cxp.apps.CxpConfig",
    "ewoa.contabilidad.apps.ContabilidadConfig",
    "ewoa.marketing.apps.MarketingConfig",
    "ewoa.nomina.apps.NominaConfig",
    "ewoa.customers.apps.CustomersConfig",
    "ewoa.utils.apps.UtilsConfig",
    "ewoa.pdf_templates.apps.PdfTemplatesConfig",
    "ewoa.informes_personalizables.apps.InformesPersonalizablesConfig",
    "ewoa.ia.apps.IaConfig",
    "ewoa.soporte_ia.apps.SoporteIaConfig",
    "ewoa.woocommerce.apps.WooCommerceConfig",
    "ewoa.mcp.apps.McpConfig",
    "ewoa.mcp_oceanic.apps.McpOceanicConfig",
    "ewoa.integraciones.apps.IntegracionesConfig",
]


def _wire_agenda_apps() -> None:
    from config.agenda_wiring import apply_agenda_wiring

    apply_agenda_wiring(installed_apps=LOCAL_APPS, middleware=[])


_wire_agenda_apps()
# https://docs.djangoproject.com/en/dev/ref/settings/#installed-apps
INSTALLED_APPS = BEFORE_DJANGO_APPS + DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# MIGRATIONS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#migration-modules
MIGRATION_MODULES = {"sites": "ewoa.contrib.sites.migrations"}

# AUTHENTICATION
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#authentication-backends
AUTHENTICATION_BACKENDS = [
    # Backend personalizado email/username
    "ewoa.users.backends.EmailOrUsernameBackend",
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-user-model
AUTH_USER_MODEL = "users.User"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-redirect-url
LOGIN_REDIRECT_URL = "users:redirect"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-url
LOGIN_URL = "account_login"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = [
    # https://docs.djangoproject.com/en/dev/topics/auth/passwords/#using-argon2-with-django
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        )
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# MIDDLEWARE
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "ewoa.core.middleware.RejectBrotliRequestContentEncodingMiddleware",
    # CORS antes de Session: preflight OPTIONS login → Access-Control-Allow-Origin.
    "corsheaders.middleware.CorsMiddleware",
    # Reintento si BD tenant inexistente
    "ewoa.core.middleware.RetryStaleTenantDbMiddleware",
    # /api/internal/ usa default DB
    "ewoa.core.middleware.InternalApiMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "ewoa.pos_qr.middleware.QrPublicTenantMiddleware",
    "ewoa.pos.middleware.PrintBridgeAgentTenantMiddleware",
    "ewoa.facturacion_qr.middleware.FacturacionQrPublicTenantMiddleware",
    "ewoa.woocommerce.middleware.WooCommerceWebhookTenantMiddleware",
    "ewoa.contabilidad.middleware.erp_pyme_webhook.ErpPymeWebhookTenantMiddleware",
    "ewoa.marketing.middleware.MarketingPublicTenantMiddleware",
    "ewoa.users.middleware.RevokedSessionMiddleware",
    "ewoa.core.middleware.RenovacionActivaMiddleware",
    # SQSWebhookAuthMiddleware (comentado: módulo no existe)
    "ewoa.core.middleware.DynamicDatabaseMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.common.BrokenLinkEmailsMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "ewoa.audit.middleware.AuditMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "ewoa.utils.xss_middleware.XSSProtectionMiddleware",
    "ewoa.utils.error_cleanup_middleware.ErrorCleanupMiddleware",
    "ewoa.core.server_error_log_middleware.ServerErrorLogMiddleware",
]


def _wire_agenda_middleware() -> None:
    from config.agenda_wiring import apply_agenda_wiring

    apply_agenda_wiring(installed_apps=[], middleware=MIDDLEWARE)


_wire_agenda_middleware()

CORS_ALLOW_CREDENTIALS = True

# Headers axios (Content-Type + X-CSRFToken); default_headers incluye x-csrftoken.
from corsheaders.defaults import default_headers  # noqa: E402  # pylint: disable=C0413

CORS_ALLOW_HEADERS = (
    *default_headers,
    "x-csrftoken",
    "x-csrf-token",
    "cache-control",
    "pragma",
)

# Headers expuestos a axios (p. ej. ERP Pyme al pagar con PDF).
CORS_EXPOSE_HEADERS = (
    "content-disposition",
    "x-oceanic-fecha-actualizada-envio",
    "x-oceanic-milestone-primera-venta",
    "x-oceanic-racha-ventas-completada",
    "x-oceanic-erp-pyme",
)

# STATIC
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#static-root
STATIC_ROOT = str(ROOT_DIR / "staticfiles")
# https://docs.djangoproject.com/en/dev/ref/settings/#static-url
STATIC_URL = "/static/"
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [str(APPS_DIR / "static")]
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-root
MEDIA_ROOT = str(APPS_DIR / "media")
# https://docs.djangoproject.com/en/dev/ref/settings/#media-url
MEDIA_URL = "/media/"

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES = [
    {
        # https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # https://docs.djangoproject.com/en/dev/ref/settings/#template-dirs
        "DIRS": [str(APPS_DIR / "templates")],
        "OPTIONS": {
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-loaders
            # https://docs.djangoproject.com/en/dev/ref/templates/api/#loader-types
            "builtins": [
                "ewoa.pdf_templates.templatetags.number_format",
            ],
            "loaders": [
                "django.template.loaders.app_directories.Loader",
            ],
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-context-processors
            "context_processors": [
                "constance.context_processors.config",
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "ewoa.utils.context_processors.settings_context",
            ],
        },
    }
]

# https://docs.djangoproject.com/en/dev/ref/settings/#form-renderer
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

# http://django-crispy-forms.readthedocs.io/en/latest/install.html#template-packs
CRISPY_TEMPLATE_PACK = "bootstrap4"

# FIXTURES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#fixture-dirs
FIXTURE_DIRS = (str(APPS_DIR / "fixtures"),)

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-httponly
SESSION_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-httponly
CSRF_COOKIE_HTTPONLY = False
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-browser-xss-filter
SECURE_BROWSER_XSS_FILTER = True
# https://docs.djangoproject.com/en/dev/ref/settings/#x-frame-options
X_FRAME_OPTIONS = "DENY"

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend"
)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-timeout
EMAIL_TIMEOUT = 5

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL.
ADMIN_URL = "admin/"
# https://docs.djangoproject.com/en/dev/ref/settings/#admins
ADMINS = [("""Oceanic""", "admin@oceanic.com")]
# https://docs.djangoproject.com/en/dev/ref/settings/#managers
MANAGERS = ADMINS

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "%(asctime)s %(levelname)-8s %(name)s %(message)s"}
    },
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "ewoa.woocommerce.order_webhook": {
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}


# django-allauth
# ------------------------------------------------------------------------------
ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", True)
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_AUTHENTICATION_METHOD = "username"
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_EMAIL_REQUIRED = True
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_ADAPTER = "ewoa.users.adapters.AccountAdapter"
# https://django-allauth.readthedocs.io/en/latest/configuration.html
SOCIALACCOUNT_ADAPTER = "ewoa.users.adapters.SocialAccountAdapter"

# Google OAuth2 settings
# ------------------------------------------------------------------------------
GOOGLE_CLIENT_ID = env(
    "GOOGLE_CLIENT_ID",
    default="832957563259-8r1ro9f82tvvf6bd28eeotb18vopl9j8.apps.googleusercontent.com",
)
GOOGLE_CLIENT_SECRET = env(
    "GOOGLE_CLIENT_SECRET",
    default=(
        "client_secret_832957563259-8r1ro9f82tvvf6bd28eeotb18vopl9j8"
        ".apps.googleusercontent.com"
    ),
)

# django-rest-framewoark
# -------------------------------------------------------------------------------
# django-rest-framewoark - https://www.django-rest-framewoark.org/api-guide/settings/
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_METADATA_CLASS": "ewoa.core.api.serializers.FkMetadata",
    "DEFAULT_FILTER_BACKENDS": ("django_filters.rest_framework.DjangoFilterBackend",),
    "EXCEPTION_HANDLER": "ewoa.utils.exception_handler.exception_handler",
}

# Grappelli
# ------------------------------------------------------------------------------
# https://django-grappelli.readthedocs.io/en/latest/customization.html#available-settings
GRAPPELLI_ADMIN_TITLE = "ERP Oceanic"
GRAPPELLI_INDEX_DASHBOARD = "ewoa.dashboard.CustomIndexDashboard"


# Constance
# ------------------------------------------------------------------------------
# https://django-constance.readthedocs.io/en/latest/index.html
CONSTANCE_BACKEND = "constance.backends.database.DatabaseBackend"
CONSTANCE_CONFIG = {
    "NOMBRE_EMPRESA": (
        "Oceanic",
        "Nombre de la empresa para mostrar en la plataforma.",
    ),
    "INVENTORY_CREAR_CONSECUTIVOS_AUTOMATICAMENTE": (
        True,
        "Crear consecutivos automáticos al crear un nuevo documento.",
    ),
}

CSRF_COOKIE_NAME = "test_cookiecsrf"

# Sesión única (LOGIN_CLEAR_OTHER_SESSIONS): texto guardado en sesiones invalidadas.
SESSION_REVOKED_DETAIL_MESSAGE = env(
    "SESSION_REVOKED_DETAIL_MESSAGE",
    default=(
        "Tu sesión fue cerrada porque iniciaste sesión "
        "en otro dispositivo o navegador."
    ),
)

# Debe coincidir con admin-back: cifra/descifra bd_password_user de empresas.
# Si falta en el env del contenedor, migrate_empresa / router fallan con
# "Fernet key must be 32 url-safe base64-encoded bytes".
FERNET_KEY = env("FERNET_KEY", default="")

# Amazon SES (correos transaccionales HTML)
# ------------------------------------------------------------------------------
AWS_SES_ACCESS_KEY_ID = env("AWS_SES_ACCESS_KEY_ID", default="")
AWS_SES_SECRET_ACCESS_KEY = env("AWS_SES_SECRET_ACCESS_KEY", default="")
AWS_SES_REGION = env("AWS_SES_REGION", default="us-east-2")
AWS_SES_FROM_EMAIL = env("AWS_SES_FROM_EMAIL", default="")
AWS_SES_FROM_NAME = env("AWS_SES_FROM_NAME", default="Unno ERP - Oceanic")
AWS_SES_CONFIGURATION_SET = env("AWS_SES_CONFIGURATION_SET", default="")

# Logo en correos HTML (URL pública en S3/CDN)
EMAIL_LOGO_URL = (
    env(
        "EMAIL_LOGO_URL",
        default=(
            "https://ewo-imagenes-publicas.s3.us-east-2.amazonaws.com/"
            "Logo_Oficial_02.jpg-removebg-preview.png"
        ),
    )
    or ""
).strip() or None
ERP_LOGIN_URL = (
    (env("ERP_LOGIN_URL", default="https://oceanicunno.com") or "").strip().rstrip("/")
)

# Usuario soporte Oceanic — plantilla global auto-creada al provisionar empresas nuevas.
OCEANIC_SOPORTE_EMAIL = (
    (env("OCEANIC_SOPORTE_EMAIL", default="oceanicsoporte@oceanicsa.com") or "")
    .strip()
    .lower()
)
OCEANIC_SOPORTE_PASSWORD = (
    env("OCEANIC_SOPORTE_PASSWORD", default="") or ""
).strip() or None
# Plantillas auto-creadas al provisionar empresas (misma contraseña que soporte).
# Por defecto: soporte + desarrollo + implementación + comercial @ dominio de soporte.
OCEANIC_SERVICIO_GLOBAL_EMAILS = env.list(
    "OCEANIC_SERVICIO_GLOBAL_EMAILS",
    default=[],
)

# Base pública del backend, usada en enlaces de baja de campañas (marketing)
ERP_PUBLIC_API_URL = (env("ERP_PUBLIC_API_URL", default="") or "").strip().rstrip("/")
MARKETING_PUBLIC_TOKEN_SECRET = (
    env("MARKETING_PUBLIC_TOKEN_SECRET", default="") or ""
).strip() or None
MARKETING_SES_WEBHOOK_SECRET = (
    env("MARKETING_SES_WEBHOOK_SECRET", default="") or ""
).strip() or None

# WooCommerce → ERP (delivery_url de webhooks; prioridad sobre api_url en BD)
# ------------------------------------------------------------------------------
WOOCOMMERCE_ERP_PUBLIC_URL = (
    env("WOOCOMMERCE_ERP_PUBLIC_URL", default="") or ""
).strip().rstrip("/") or None
API_PUBLIC_URL = (env("API_PUBLIC_URL", default="") or "").strip().rstrip("/") or None

# RPA Service
# ------------------------------------------------------------------------------
RPA_BASE_URL = os.environ.get("RPA_BASE_URL", "http://localhost:3000")
RPA_API_TOKEN = os.environ.get("RPA_API_TOKEN", "")
RPA_TIMEOUT_SECONDS = int(os.environ.get("RPA_TIMEOUT_SECONDS", "800"))

# PrintNode (impresoras POS / KDS / monedero) — clave compartida del servidor
# ------------------------------------------------------------------------------
PRINTNODE_API_KEY = (env("PRINTNODE_API_KEY", default="") or "").strip()

# PrintBridge — agente local Oceanic (JWT agente + clave tenant opcional)
PRINT_BRIDGE_JWT_SECRET = (env("PRINT_BRIDGE_JWT_SECRET", default="") or "").strip()
PRINT_BRIDGE_TENANT_KEY = (env("PRINT_BRIDGE_TENANT_KEY", default="") or "").strip()
PRINT_BRIDGE_RELEASES_DIR = env("PRINT_BRIDGE_RELEASES_DIR", default="") or None

# AWS SQS Configuration for Faclatam
# ------------------------------------------------------------------------------
# SSO Mensajería / Comercial (AppsMenu en ERP web)
# ── Conciliación Bancaria — Portal externo ────────────────────────────────────
# URL base del portal (ej. https://conciliacion.oceanicsa.com).
# El SSO se hace POST a <URL>/auth/iniciar-sesion con { nit, empresa, origen, token }.
CONCILIACION_SSO_PORTAL_URL = env(
    "CONCILIACION_SSO_PORTAL_URL",
    default="https://conciliacion.oceanicsa.com",
)
# Clave secreta HS256 para firmar el JWT que el portal valida.
CONCILIACION_JWT_SECRET = env("CONCILIACION_JWT_SECRET", default="")
# Vigencia del JWT de conciliación en horas (máximo 72 según especificación).
CONCILIACION_JWT_EXPIRY_H = env.int("CONCILIACION_JWT_EXPIRY_H", default=72)
# ──────────────────────────────────────────────────────────────────────────────

MENSAJERIA_SSO_URL = env(
    "MENSAJERIA_SSO_URL",
    default="https://mensajeria.oceanicsa.com/api/sso",
)
MENSAJERIA_SSO_SECRET = env("MENSAJERIA_SSO_SECRET", default="")
# OSD — mismo X-SSO-Secret que mensajería si no hay OCEANIC_SSO_SECRET
OCEANIC_SSO_SECRET = env("OCEANIC_SSO_SECRET", default="")
OSD_SSO_URL = env(
    "OSD_SSO_URL",
    default="https://osdpruebas.oceanicsa.com/api/sso/login/",
)
# Slug de cuenta en OSD (multi-tenant). Oceanic Unno usa "oceanicsa".
OSD_SSO_CUENTA_URL = env("OSD_SSO_CUENTA_URL", default="oceanicsa")

# ConsultarFEL (Oceanic legacy) — Software ID / PIN para habilitación Dian
# ------------------------------------------------------------------------------
ERP_UNNO_TOKEN = (env("ERP_UNNO_TOKEN", default="") or "").strip()
_CONSULTAR_FEL_URLS_RAW = (env("CONSULTAR_FEL_BASE_URLS", default="") or "").strip()
CONSULTAR_FEL_BASE_URLS = [
    u.strip().rstrip("/") for u in _CONSULTAR_FEL_URLS_RAW.split(",") if u.strip()
]
if not CONSULTAR_FEL_BASE_URLS:
    CONSULTAR_FEL_BASE_URLS = [
        "http://consultarfel2.oceanicsa.com",
        "http://consultarfel3.oceanicsa.com",
        "http://consultarfel4.oceanicsa.com",
        "http://consultarfel5.oceanicsa.com",
    ]

FACLATAM_SQS_REGION = env("FACLATAM_SQS_REGION", default="us-east-2")
FACLATAM_SQS_REQUEST_QUEUE_URL = env("FACLATAM_SQS_REQUEST_QUEUE_URL", default="")
FACLATAM_SQS_CALLBACK_QUEUE_URL = env("FACLATAM_SQS_CALLBACK_QUEUE_URL", default="")
FACLATAM_SQS_DLQ_URL = env("FACLATAM_SQS_DLQ_URL", default="")

# SQS Webhook Authentication
# ------------------------------------------------------------------------------
# Palabra clave para autenticar webhooks que vienen de SQS/Faclatam
# Debe configurarse en variables de entorno y debe coincidir con la que envía SQS
SQS_WEBHOOK_AUTH_KEY = env("SQS_WEBHOOK_AUTH_KEY", default="")

# Faclatam Callback Configuration
# ------------------------------------------------------------------------------
# Token callbacks Faclatam (evolución futura OAuth/HMAC)
FACLATAM_CALLBACK_TOKEN = env("FACLATAM_CALLBACK_TOKEN", default="")
# URL completa del endpoint de callback (usado en el payload enviado a Faclatam)
FACLATAM_CALLBACK_URL = env(
    "FACLATAM_CALLBACK_URL",
    default="http://adminv2.oceanicunno.com/api/faclatam/callback",
)

# Faclatam API Configuration
# ------------------------------------------------------------------------------
# APIDIAN/Faclatam sin barra final. URL_BASE_FACLATAM en .env o FACLATAM_API_URL.
URL_BASE_FACLATAM = (env("URL_BASE_FACLATAM", default="") or "").strip().rstrip("/")
FACLATAM_API_URL = env("FACLATAM_API_URL", default="").rstrip("/")
# Endpoint a llamar en modo producción (APIDIAN usa /api/ubl2.1/invoice, etc.)
FACLATAM_API_ENDPOINT = env("FACLATAM_API_ENDPOINT", default="/api/ubl2.1/invoice")
# Token de un usuario APIDIAN (api_token). Requerido cuando FACLATAM_MODO_PRUEBA=False
FACLATAM_API_KEY = env("FACLATAM_API_KEY", default="")
# IDSoftware para el body de la petición a APIDIAN (ej. numbering-range)
FACLATAM_ID_SOFTWARE = env("FACLATAM_ID_SOFTWARE", default="")
# True = payload completo a API; False = solo IDSoftware si está definido.
FACLATAM_ENVIAR_PAYLOAD_COMPLETO = env.bool(
    "FACLATAM_ENVIAR_PAYLOAD_COMPLETO", default=False
)
FACLATAM_TIMEOUT = env.int("FACLATAM_TIMEOUT", default=60)
FACLATAM_RPS_LIMIT = env.int("FACLATAM_RPS_LIMIT", default=10)  # Requests per minute
# Número de peticiones a acumular y enviar al servidor en paralelo ("de una")
FACLATAM_BURST_SIZE = env.int("FACLATAM_BURST_SIZE", default=10)
FACLATAM_MODO_PRUEBA = env.bool(
    "FACLATAM_MODO_PRUEBA", default=False
)  # Modo prueba con API pública (PokeAPI)

# Faclatam retry/backoff (segundos)
# ------------------------------------------------------------------------------
# Backoff exponencial: delay = min(max_delay, base_delay * 2^intentos)
# Nota: se aplica tanto en pruebas como en producción (solo cambia por env vars).
FACLATAM_RETRY_BASE_SECONDS = env.int("FACLATAM_RETRY_BASE_SECONDS", default=5)
FACLATAM_RETRY_MAX_SECONDS = env.int("FACLATAM_RETRY_MAX_SECONDS", default=15)

# Admin API (erp-web-admin-back) - consumo servicio a servicio
# ------------------------------------------------------------------------------
# URL base del admin (sin barra final). Ej.: https://admin-api.ejemplo.com
ADMIN_API_BASE_URL = env.str("ADMIN_API_BASE_URL", default="").rstrip("/")
# Token compartido: mismo valor que ERP_SERVICE_TOKEN en erp-web-admin-back
ADMIN_SERVICE_TOKEN = env.str("ADMIN_SERVICE_TOKEN", default="")

# Consulta DIAN pública (externos): POST /api/public/consulta-dian/<token>/
CONSULTA_DIAN_PUBLIC_TOKEN = env.str("CONSULTA_DIAN_PUBLIC_TOKEN", default="")
CONSULTA_DIAN_PUBLIC_EMPRESA_ID = env.int("CONSULTA_DIAN_PUBLIC_EMPRESA_ID", default=15)

# Centro de ayudas (smartpath-assist) — fallback si admin no define help_api_base_url
HELP_API_BASE_URL = env.str("HELP_API_BASE_URL", default="").rstrip("/")

# Prueba FE admin (POST interno desde erp-web-admin-back)
# ------------------------------------------------------------------------------
PRUEBA_FE_ADMIN_EMPRESA_ID = env.int("PRUEBA_FE_ADMIN_EMPRESA_ID", default=15)
PRUEBA_FE_ADMIN_USUARIO = env.int("PRUEBA_FE_ADMIN_USUARIO", default=167)
# Nombre histórico en código; misma variable de entorno PRUEBA_FE_ADMIN_USUARIO
PRUEBA_FE_ADMIN_USUARIO_SERVICIO_ID = PRUEBA_FE_ADMIN_USUARIO
PRUEBA_FE_ADMIN_TERCERO_ID = env.int("PRUEBA_FE_ADMIN_TERCERO_ID", default=34)
PRUEBA_FE_ADMIN_FORMA_PAGO_ID = env.int("PRUEBA_FE_ADMIN_FORMA_PAGO_ID", default=8)
PRUEBA_FE_ADMIN_VENDEDOR_ID = env.int("PRUEBA_FE_ADMIN_VENDEDOR_ID", default=10)
PRUEBA_FE_ADMIN_PRODUCTO_ID = env.int("PRUEBA_FE_ADMIN_PRODUCTO_ID", default=41)
PRUEBA_FE_ADMIN_TIPO_FEP_ID = env.int("PRUEBA_FE_ADMIN_TIPO_FEP_ID", default=4)
PRUEBA_FE_ADMIN_TIPO_NCV_ID = env.int("PRUEBA_FE_ADMIN_TIPO_NCV_ID", default=5)
PRUEBA_FE_ADMIN_MOTIVO_NOTA_DIAN_ID = env.int(
    "PRUEBA_FE_ADMIN_MOTIVO_NOTA_DIAN_ID", default=2
)
PRUEBA_FE_ADMIN_TIPO_OPERACION_DIAN_ID = env.int(
    "PRUEBA_FE_ADMIN_TIPO_OPERACION_DIAN_ID", default=10
)
PRUEBA_FE_ADMIN_PREFIJO = env.str("PRUEBA_FE_ADMIN_PREFIJO", default=".")
PRUEBA_FE_ADMIN_POLL_INTERVAL_SECONDS = env.int(
    "PRUEBA_FE_ADMIN_POLL_INTERVAL_SECONDS", default=5
)
PRUEBA_FE_ADMIN_POLL_TIMEOUT_SECONDS = env.int(
    "PRUEBA_FE_ADMIN_POLL_TIMEOUT_SECONDS", default=300
)
POS_PAGO_DIAN_POLL_INTERVAL_SECONDS = env.int(
    "POS_PAGO_DIAN_POLL_INTERVAL_SECONDS", default=1
)
POS_PAGO_DIAN_POLL_TIMEOUT_SECONDS = env.int(
    "POS_PAGO_DIAN_POLL_TIMEOUT_SECONDS", default=20
)
# Bloqueo concurrente por empresa (≥ 2 × poll timeout típico)
PRUEBA_FE_ADMIN_LOCK_SECONDS = env.int("PRUEBA_FE_ADMIN_LOCK_SECONDS", default=660)

# CxC — verificación saldos (máx. filas detalle por ejecución)
# ------------------------------------------------------------------------------
CXC_VERIFICACION_SALDOS_MAX_DETALLE_ROWS = env.int(
    "CXC_VERIFICACION_SALDOS_MAX_DETALLE_ROWS", default=200
)

# Companies API (microservicio co-apidian2025) - datos empresa Faclatam
# ------------------------------------------------------------------------------
# Microservicio companies sin barra final
COMPANIES_API_URL = env.str("COMPANIES_API_URL", default="").rstrip("/")
# Token para autenticar peticiones al microservicio (mismo que COMPANIES_API_TOKEN allí)
COMPANIES_API_TOKEN = env.str("COMPANIES_API_TOKEN", default="")

# OpenAI / OpenRouter — lectura de facturas de compra con Vision (FC desde foto/PDF)
# ------------------------------------------------------------------------------
OPENAI_API_KEY = env.str("OPENAI_API_KEY", default="")
OPENAI_BASE_URL = env.str("OPENAI_BASE_URL", default="").rstrip("/") or None
OPENAI_VISION_MODEL = env.str("OPENAI_VISION_MODEL", default="gpt-4o-mini")

# OAuth buzón facturas compra (HU-01)
GMAIL_OAUTH_CLIENT_ID = env.str("GMAIL_OAUTH_CLIENT_ID", default="")
GMAIL_OAUTH_CLIENT_SECRET = env.str("GMAIL_OAUTH_CLIENT_SECRET", default="")
GMAIL_OAUTH_REDIRECT_URI = env.str("GMAIL_OAUTH_REDIRECT_URI", default="")
OUTLOOK_OAUTH_CLIENT_ID = env.str("OUTLOOK_OAUTH_CLIENT_ID", default="")
OUTLOOK_OAUTH_CLIENT_SECRET = env.str("OUTLOOK_OAUTH_CLIENT_SECRET", default="")
OUTLOOK_OAUTH_REDIRECT_URI = env.str("OUTLOOK_OAUTH_REDIRECT_URI", default="")
OUTLOOK_OAUTH_TENANT = env.str("OUTLOOK_OAUTH_TENANT", default="common")

# Agente IA Oceanic (microservicio Nefer + orquestación erp-web-back)
# ------------------------------------------------------------------------------
IA_MICROSERVICE_URL = env.str("IA_MICROSERVICE_URL", default="").rstrip("/")
IA_MICROSERVICE_TOKEN = env.str("IA_MICROSERVICE_TOKEN", default="")
IA_MICROSERVICE_TIMEOUT = env.int("IA_MICROSERVICE_TIMEOUT", default=60)
# Cupo mensual análisis IA informes (admin SuscriptorEmpresa, independiente OceanicIA)
_informe_ia_limite_raw = env("INFORME_IA_LIMITE_MENSUAL_DEFAULT", default="10")
INFORME_IA_LIMITE_MENSUAL_DEFAULT = (
    int(_informe_ia_limite_raw) if str(_informe_ia_limite_raw).strip() else 10
)
# Tope de llamadas a Nefer en la parametrización inicial (admin puede cambiarlo).
PARAMETRIZACION_AGENTE_LIMITE_DEFAULT = env.int(
    "PARAMETRIZACION_AGENTE_LIMITE_DEFAULT", default=50
)
# False: SQL válido sin confirmación extra en el chat.
IA_SQL_REQUIRES_USER_CONFIRMATION = env.bool(
    "IA_SQL_REQUIRES_USER_CONFIRMATION", default=False
)
# Cupo mensual por empresa hasta integrar lectura desde admin (vacío = sin límite)
_ia_limite_raw = env("IA_LIMITE_MENSUAL_DEFAULT", default="")
IA_LIMITE_MENSUAL_DEFAULT = int(_ia_limite_raw) if str(_ia_limite_raw).strip() else None

# Consultas DIAN — cupo mensual por defecto si la empresa no tiene límite explícito
_dian_limite_raw = env("DIAN_LIMITE_MENSUAL_DEFAULT", default="20")
DIAN_LIMITE_MENSUAL_DEFAULT = (
    int(_dian_limite_raw) if str(_dian_limite_raw).strip() else 20
)

# Lectura factura compra con IA (foto/PDF) — límite mensual por defecto
_factura_ocr_limite_raw = env("FACTURA_OCR_LIMITE_MENSUAL_DEFAULT", default="10")
FACTURA_OCR_LIMITE_MENSUAL_DEFAULT = (
    int(_factura_ocr_limite_raw) if str(_factura_ocr_limite_raw).strip() else 10
)

# Servicio al cliente — cupo mensual y tope diario por defecto
_marketing_limite_raw = env("MARKETING_LIMITE_MENSUAL_DEFAULT", default="1000")
MARKETING_LIMITE_MENSUAL_DEFAULT = (
    int(_marketing_limite_raw) if str(_marketing_limite_raw).strip() else 1000
)
_marketing_tope_diario_raw = env("MARKETING_TOPE_DIARIO_DEFAULT", default="")
MARKETING_TOPE_DIARIO_DEFAULT = (
    int(_marketing_tope_diario_raw) if str(_marketing_tope_diario_raw).strip() else None
)
MARKETING_TEXTO_LEGAL_BAJA = env.str(
    "MARKETING_TEXTO_LEGAL_BAJA",
    default=(
        "Recibes este correo porque eres cliente de la empresa. "
        "Si no deseas recibir más comunicaciones comerciales, usa el enlace de baja."
    ),
)
_marketing_hora_envio_raw = env("MARKETING_HORA_ENVIO_DEFAULT", default="0")
MARKETING_HORA_ENVIO_DEFAULT = (
    int(_marketing_hora_envio_raw) if str(_marketing_hora_envio_raw).strip() else 0
)

# WhatsApp — microservicio de envío (documento electrónico + PDF)
# ------------------------------------------------------------------------------
WHATSAPP_MICROSERVICE_URL = env.str("WHATSAPP_MICROSERVICE_URL", default="").rstrip("/")
WHATSAPP_MICROSERVICE_TOKEN = env.str("WHATSAPP_MICROSERVICE_TOKEN", default="")
WHATSAPP_MICROSERVICE_TIMEOUT = env.int("WHATSAPP_MICROSERVICE_TIMEOUT", default=60)

# Redis event bus (HU-CTB-002) — db /2 separado de caché Django y Channels
# ------------------------------------------------------------------------------
REDIS_EVENTS_URL = env.str("REDIS_EVENTS_URL", default="redis://localhost:6379/2")
REDIS_EVENTS_STREAM_DEFAULT = env.str(
    "REDIS_EVENTS_STREAM_DEFAULT", default="erp_events"
)
REDIS_EVENTS_CONSUMER_BLOCK_MS = env.int("REDIS_EVENTS_CONSUMER_BLOCK_MS", default=5000)
REDIS_EVENTS_STREAM_MAXLEN = env.int("REDIS_EVENTS_STREAM_MAXLEN", default=0)
REDIS_EVENTS_STREAM_CONTABILIDAD = env.str(
    "REDIS_EVENTS_STREAM_CONTABILIDAD",
    default="",
)
CONTABILIDAD_EVENTS_CONSUMER_GROUP = env.str(
    "CONTABILIDAD_EVENTS_CONSUMER_GROUP",
    default="contabilidad_workers",
)
CONTABILIDAD_EVENTS_CONSUMER_NAME = env.str(
    "CONTABILIDAD_EVENTS_CONSUMER_NAME",
    default="",
)
CONTABILIDAD_EVENTS_BATCH_SIZE = env.int("CONTABILIDAD_EVENTS_BATCH_SIZE", default=10)
REDIS_EVENTS_STREAM_INTEGRACIONES = env.str(
    "REDIS_EVENTS_STREAM_INTEGRACIONES",
    default="",
)
INTEGRACION_EVENTS_CONSUMER_GROUP = env.str(
    "INTEGRACION_EVENTS_CONSUMER_GROUP",
    default="integraciones_workers",
)
INTEGRACION_EVENTS_CONSUMER_NAME = env.str(
    "INTEGRACION_EVENTS_CONSUMER_NAME",
    default="",
)
INTEGRACION_EVENTS_BATCH_SIZE = env.int("INTEGRACION_EVENTS_BATCH_SIZE", default=10)

# ------------------------------------------------------------------------------
# SERVIDOR MCP
# ------------------------------------------------------------------------------
MCP_PERMITIR_ANONIMO = env.bool("MCP_PERMITIR_ANONIMO", default=False)
MCP_ORIGENES_PERMITIDOS = env.list(
    "MCP_ORIGENES_PERMITIDOS",
    default=["https://chatgpt.com", "https://claude.ai"],
)
MCP_RESOURCE_URL = env("MCP_RESOURCE_URL", default="http://localhost:8085/mcp")
MCP_ISSUER_URL = env("MCP_ISSUER_URL", default="http://localhost:8085")
MCP_OCEANIC_RESOURCE_URL = env(
    "MCP_OCEANIC_RESOURCE_URL",
    default="http://localhost:8085/mcp-oceanic",
)
MCP_OCEANIC_ISSUER_URL = env(
    "MCP_OCEANIC_ISSUER_URL",
    default=MCP_ISSUER_URL,
)
MCP_OCEANIC_PERMITIR_ANONIMO = env.bool("MCP_OCEANIC_PERMITIR_ANONIMO", default=False)
MCP_OCEANIC_PDF_MAX_BYTES = env.int("MCP_OCEANIC_PDF_MAX_BYTES", default=12_000_000)
# Login ERP (Vue). OAuth redirige con ``next`` al authorize API.
MCP_OAUTH_LOGIN_URL = (
    (env("MCP_OAUTH_LOGIN_URL", default="") or ERP_LOGIN_URL).strip().rstrip("/")
)

# Par de claves RSA con el que se firman los access tokens. Sin valor por
# defecto a propósito: un servidor que arranque con una clave conocida emitiría
# tokens que cualquiera podría falsificar. La ausencia se detecta al emitir.
MCP_JWT_PRIVATE_KEY = env("MCP_JWT_PRIVATE_KEY", default="")
MCP_JWT_PUBLIC_KEY = env("MCP_JWT_PUBLIC_KEY", default="")
MCP_ACCESS_TOKEN_MINUTOS = env.int("MCP_ACCESS_TOKEN_MINUTOS", default=15)
MCP_REFRESH_TOKEN_DIAS = env.int("MCP_REFRESH_TOKEN_DIAS", default=30)
