"""Excepciones del bus de eventos Redis."""

from __future__ import annotations


class EventQueueError(Exception):
    """Error base del bus de eventos."""


class EventQueueConnectionError(EventQueueError):
    """No se pudo conectar o hacer ping a Redis de eventos."""


class EventQueuePublishError(EventQueueError):
    """Fallo al publicar en el stream."""


class EventQueueConsumeError(EventQueueError):
    """Fallo al leer o confirmar mensajes del stream."""
