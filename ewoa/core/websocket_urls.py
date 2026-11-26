"""
URLs para WebSocket routing.
"""

from django.urls import path

from ewoa.core.consumers import NotificationConsumer
from ewoa.pos.consumers.print_bridge_consumer import PrintBridgeAgentConsumer

websocket_urlpatterns = [
    path("ws/notificaciones/", NotificationConsumer.as_asgi()),
    path("ws/print-bridge/", PrintBridgeAgentConsumer.as_asgi()),
]
