"""Publicación de eventos en Redis Streams."""

from __future__ import annotations

import logging
from typing import Callable

from django.db import transaction

from ewoa.core.queue.client import get_events_redis
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.exceptions import EventQueuePublishError

logger = logging.getLogger(__name__)

LOG_PREFIX = "[EVENT_QUEUE]"


class EventPublisher:
    """Publica sobres de evento en un stream Redis."""

    @staticmethod
    def publish(
        stream: str,
        envelope: EventEnvelope,
        *,
        maxlen: int | None = None,
    ) -> str:
        """
        Encola un evento con ``XADD``.

        Returns:
            ID del mensaje en el stream (ej. ``1739...-0``).
        """
        if not stream or not str(stream).strip():
            raise ValueError("stream es requerido")
        try:
            redis_client = get_events_redis()
            kwargs: dict = {}
            if maxlen is not None and maxlen > 0:
                kwargs["maxlen"] = maxlen
                kwargs["approximate"] = True
            message_id = redis_client.xadd(
                stream,
                envelope.to_stream_fields(),
                **kwargs,
            )
            logger.info(
                "%s publicado stream=%s event_type=%s tenant_id=%s correlation_id=%s msg_id=%s",
                LOG_PREFIX,
                stream,
                envelope.event_type,
                envelope.tenant_id,
                envelope.correlation_id,
                message_id,
            )
            return str(message_id)
        except Exception as exc:
            logger.exception(
                "%s fallo XADD stream=%s event_type=%s: %s",
                LOG_PREFIX,
                stream,
                envelope.event_type,
                exc,
            )
            raise EventQueuePublishError(
                f"No se pudo publicar el evento {envelope.event_type} en la cola."
            ) from exc

    @staticmethod
    def publish_on_commit(
        stream: str, envelope: EventEnvelope, **publish_kwargs
    ) -> None:
        """Publica solo tras commit exitoso de la transacción ORM actual."""
        transaction.on_commit(
            lambda: EventPublisher.publish(stream, envelope, **publish_kwargs)
        )

    @staticmethod
    def publish_on_commit_with(
        factory: Callable[[], tuple[str, EventEnvelope]],
        **publish_kwargs,
    ) -> None:
        """``on_commit`` que resuelve stream y sobre en el momento del commit."""
        transaction.on_commit(
            lambda: EventPublisher._publish_from_factory(factory, **publish_kwargs)
        )

    @staticmethod
    def _publish_from_factory(
        factory: Callable[[], tuple[str, EventEnvelope]],
        **publish_kwargs,
    ) -> None:
        stream, envelope = factory()
        EventPublisher.publish(stream, envelope, **publish_kwargs)
