"""Cliente Redis dedicado al bus de eventos (db /2, separado de caché y Channels)."""

from __future__ import annotations

import logging
import threading
from typing import Optional

import redis
from django.conf import settings

from ewoa.core.queue.exceptions import EventQueueConnectionError

logger = logging.getLogger(__name__)

LOG_PREFIX = "[EVENT_QUEUE]"

_lock = threading.Lock()
_client: Optional[redis.Redis] = None


def get_events_redis() -> redis.Redis:
    """Singleton redis-py para streams de eventos."""
    global _client
    if _client is not None:
        return _client
    with _lock:
        if _client is not None:
            return _client
        url = getattr(settings, "REDIS_EVENTS_URL", "redis://localhost:6379/2")
        try:
            _client = redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=10,
            )
            _client.ping()
            logger.info("%s conexión Redis OK (%s)", LOG_PREFIX, url)
        except Exception as exc:
            _client = None
            logger.exception("%s no se pudo conectar a Redis: %s", LOG_PREFIX, exc)
            raise EventQueueConnectionError(
                "No se pudo conectar al bus de eventos (Redis). "
                "Intente de nuevo en unos minutos."
            ) from exc
    return _client


def ping_events_redis() -> None:
    """Comprueba disponibilidad; lanza ``EventQueueConnectionError`` si falla."""
    get_events_redis().ping()


def reset_events_redis_client() -> None:
    """Cierra el cliente (tests o recarga de settings)."""
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:
                pass
            _client = None


def default_stream_name() -> str:
    return getattr(settings, "REDIS_EVENTS_STREAM_DEFAULT", "erp_events")
