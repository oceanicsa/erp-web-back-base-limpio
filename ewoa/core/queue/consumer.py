"""Consumo de eventos desde Redis Streams (consumer groups)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from django.conf import settings
from redis.exceptions import ResponseError

from ewoa.core.queue.client import get_events_redis
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.exceptions import EventQueueConsumeError

logger = logging.getLogger(__name__)

LOG_PREFIX = "[EVENT_QUEUE]"

EventHandler = Callable[[EventEnvelope], None]


@dataclass(frozen=True)
class StreamMessage:
    """Mensaje leído de un stream con su ID Redis."""

    stream: str
    message_id: str
    envelope: EventEnvelope


class EventConsumer:
    """Lee y confirma mensajes con ``XREADGROUP`` / ``XACK``."""

    @staticmethod
    def ensure_group(stream: str, group: str, *, start_id: str = "0") -> None:
        """Crea el consumer group si no existe (``MKSTREAM``)."""
        if not stream or not group:
            raise ValueError("stream y group son requeridos")
        redis_client = get_events_redis()
        try:
            redis_client.xgroup_create(stream, group, id=start_id, mkstream=True)
            logger.info("%s grupo creado stream=%s group=%s", LOG_PREFIX, stream, group)
        except ResponseError as exc:
            if "BUSYGROUP" in str(exc):
                return
            raise EventQueueConsumeError(
                f"No se pudo crear el grupo de consumo {group} en {stream}."
            ) from exc

    @staticmethod
    def read_pending(
        stream: str,
        group: str,
        consumer_name: str,
        *,
        count: int = 10,
        block_ms: int | None = None,
    ) -> list[StreamMessage]:
        """Lee mensajes entregados pero no confirmados (PEL), stream id ``0``."""
        if block_ms is None:
            block_ms = 1
        redis_client = get_events_redis()
        try:
            rows = redis_client.xreadgroup(
                groupname=group,
                consumername=consumer_name,
                streams={stream: "0"},
                count=max(1, count),
                block=block_ms,
            )
        except Exception as exc:
            raise EventQueueConsumeError(
                f"No se pudieron leer pendientes de {stream} (grupo {group})."
            ) from exc

        messages: list[StreamMessage] = []
        for stream_name, entries in rows or []:
            for message_id, fields in entries:
                messages.append(
                    StreamMessage(
                        stream=stream_name,
                        message_id=message_id,
                        envelope=EventEnvelope.from_stream_fields(fields),
                    )
                )
        return messages

    @staticmethod
    def read(
        stream: str,
        group: str,
        consumer_name: str,
        *,
        count: int = 10,
        block_ms: int | None = None,
    ) -> list[StreamMessage]:
        """Lee mensajes nuevos (``>``) del grupo."""
        if block_ms is None:
            block_ms = int(getattr(settings, "REDIS_EVENTS_CONSUMER_BLOCK_MS", 5000))
        redis_client = get_events_redis()
        try:
            rows = redis_client.xreadgroup(
                groupname=group,
                consumername=consumer_name,
                streams={stream: ">"},
                count=max(1, count),
                block=block_ms,
            )
        except Exception as exc:
            raise EventQueueConsumeError(
                f"No se pudieron leer mensajes de {stream} (grupo {group})."
            ) from exc

        messages: list[StreamMessage] = []
        for stream_name, entries in rows or []:
            for message_id, fields in entries:
                messages.append(
                    StreamMessage(
                        stream=stream_name,
                        message_id=message_id,
                        envelope=EventEnvelope.from_stream_fields(fields),
                    )
                )
        return messages

    @staticmethod
    def ack(stream: str, group: str, message_id: str) -> int:
        """Confirma procesamiento exitoso (``XACK``)."""
        try:
            return int(get_events_redis().xack(stream, group, message_id))
        except Exception as exc:
            raise EventQueueConsumeError(
                f"No se pudo confirmar el mensaje {message_id} en {stream}."
            ) from exc

    @staticmethod
    def process_batch(
        stream: str,
        group: str,
        consumer_name: str,
        handler: EventHandler,
        *,
        count: int = 10,
        block_ms: int | None = None,
    ) -> int:
        """
        Lee un lote, invoca ``handler`` por mensaje y hace ACK si no lanza excepción.

        Primero drena la PEL (pendientes sin ACK, p. ej. tras caída del worker) y
        luego lee mensajes nuevos (``>``).

        Returns:
            Cantidad de mensajes confirmados.
        """
        EventConsumer.ensure_group(stream, group)
        pending = EventConsumer.read_pending(
            stream,
            group,
            consumer_name,
            count=count,
            block_ms=1,
        )
        messages = list(pending)
        remaining = max(0, count - len(messages))
        if remaining > 0 or not messages:
            messages.extend(
                EventConsumer.read(
                    stream,
                    group,
                    consumer_name,
                    count=count if not messages else remaining,
                    block_ms=block_ms,
                )
            )
        processed = 0
        for msg in messages:
            try:
                handler(msg.envelope)
            except Exception:
                logger.exception(
                    "%s handler falló stream=%s msg_id=%s correlation_id=%s",
                    LOG_PREFIX,
                    stream,
                    msg.message_id,
                    msg.envelope.correlation_id,
                )
                continue
            EventConsumer.ack(stream, group, msg.message_id)
            processed += 1
        return processed
