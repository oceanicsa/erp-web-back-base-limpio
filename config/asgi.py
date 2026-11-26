"""
ASGI config para soportar WebSockets con Django Channels.

Este archivo expone el ASGI callable como una variable de nivel de módulo llamada ``application``.

Para más información sobre este archivo, consulta:
https://docs.djangoproject.com/en/dev/howto/deployment/asgi/
"""

import os
import sys
from pathlib import Path

from django.core.asgi import get_asgi_application

# This allows easy placement of apps within the interior
ROOT_DIR = Path(__file__).resolve(strict=True).parent.parent
sys.path.append(str(ROOT_DIR / "ewo"))

# Establecer el módulo de settings antes de importar Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

# Inicializar Django ASGI application
django_asgi_app = get_asgi_application()

# Importar Channels después de inicializar Django
from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.conf import settings

# Importar las rutas de WebSocket
from ewoa.core import websocket_urls

# --- Capa WebSocket (Django Channels) ---
#
# Flujo de una petición entrante:
# 1. Uvicorn entrega el scope ASGI a ``application`` (ProtocolTypeRouter).
# 2. Si ``type == "websocket"``, entra en ``websocket_application`` (cadena de middlewares).
# 3. ``AuthMiddlewareStack``: rellena ``scope["user"]`` desde la sesión Django (cookies del
#    handshake). El consumer (p. ej. ``NotificationConsumer``) puede asumir usuario autenticado.
# 4. ``URLRouter``: enruta por path (ver ``ewoa/core/websocket_urls.py``).
#
# ``DEBUG`` vs no ``DEBUG``:
# - Con ``DEBUG=True``: solo ``AuthMiddlewareStack`` + router. Útil en local: el header
#   ``Origin`` del handshake no se valida contra ``ALLOWED_HOSTS`` (menos fricción con
#   Vite, IPs, puertos distintos).
# - Con ``DEBUG=False``: se envuelve con ``AllowedHostsOriginValidator``: el ``Origin`` del
#   cliente debe ser un host permitido por Django (mitiga conexiones cross-site no deseadas).
#   El front debe abrir el WS hacia un origen coherente con las cookies de sesión (mismo sitio
#   o configuración explícita de dominio/SameSite en settings).
#
# El tráfico HTTP sigue yendo a ``django_asgi_app``; WebSocket y HTTP comparten settings
# y modelos, pero el consumer es async (Channels), no las vistas WSGI clásicas.
_ws_skip_origin_validator = settings.DEBUG or getattr(settings, "TESTING", False)
if _ws_skip_origin_validator:
    websocket_application = AuthMiddlewareStack(
        URLRouter(websocket_urls.websocket_urlpatterns)
    )
else:
    websocket_application = AllowedHostsOriginValidator(
        AuthMiddlewareStack(URLRouter(websocket_urls.websocket_urlpatterns))
    )

application = ProtocolTypeRouter(
    {
        # Peticiones HTTP/S: vistas Django, DRF, admin, etc.
        "http": django_asgi_app,
        # Upgrade a WebSocket: notificaciones en tiempo real (Redis channel layer en el consumer).
        "websocket": websocket_application,
    }
)
