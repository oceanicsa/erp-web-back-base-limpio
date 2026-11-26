"""Consumidor Redis de la pasarela de integraciones."""

from __future__ import annotations

import logging
import socket

from django.conf import settings
from django.db import close_old_connections

from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.integraciones.constants import (
    EVENT_ENTREGAR_WEBHOOK,
    EVENT_PROCESAR_MENSAJE,
)
from ewoa.integraciones.services.cola_integracion import stream_integraciones
from ewoa.integraciones.services.mensaje_procesador_service import (
    IntegracionMensajeProcesadorService,
)
from ewoa.integraciones.services.webhook_entrega_service import (
    IntegracionWebhookEntregaService,
)

logger = logging.getLogger(__name__)
LOG_PREFIX = "[INTEGRACION_CONSUMIDOR]"


def consumer_group_integraciones() -> str:
    return getattr(
        settings,
        "INTEGRACION_EVENTS_CONSUMER_GROUP",
        "integraciones_workers",
    )


def consumer_name_integraciones() -> str:
    custom = getattr(settings, "INTEGRACION_EVENTS_CONSUMER_NAME", None)
    if custom:
        return str(custom).strip()
    return f"int-{socket.gethostname()}"


class IntegracionEventConsumerService:
    @classmethod
    def ensure_group(cls) -> None:
        stream = stream_integraciones()
        EventConsumer.ensure_group(stream, consumer_group_integraciones())

    @classmethod
    def handle_envelope(cls, envelope: EventEnvelope) -> None:
        close_old_connections()
        try:
            if envelope.event_type == EVENT_PROCESAR_MENSAJE:
                mensaje_id = (envelope.payload or {}).get("mensaje_id")
                if mensaje_id:
                    IntegracionMensajeProcesadorService.procesar_mensaje_por_id(
                        envelope.tenant_id,
                        str(mensaje_id),
                    )
            elif envelope.event_type == EVENT_ENTREGAR_WEBHOOK:
                evento_id = (envelope.payload or {}).get("evento_id")
                if evento_id:
                    IntegracionWebhookEntregaService.entregar_por_id(
                        envelope.tenant_id,
                        str(evento_id),
                    )
            else:
                logger.warning(
                    "%s event_type ignorado: %s",
                    LOG_PREFIX,
                    envelope.event_type,
                )
        finally:
            close_old_connections()

    @classmethod
    def process_batch(
        cls,
        count: int | None = None,
        block_ms: int | None = None,
    ) -> int:
        stream = stream_integraciones()
        group = consumer_group_integraciones()
        consumer = consumer_name_integraciones()
        cls.ensure_group()

        if count is None:
            count = int(getattr(settings, "INTEGRACION_EVENTS_BATCH_SIZE", 10))
        if block_ms is None:
            block_ms = int(getattr(settings, "REDIS_EVENTS_CONSUMER_BLOCK_MS", 5000))

        return EventConsumer.process_batch(
            stream,
            group,
            consumer,
            cls.handle_envelope,
            count=count,
            block_ms=block_ms,
        )
