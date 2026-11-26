"""Consumidor Redis de eventos de contabilización (HU-CTB-002 F3)."""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import close_old_connections

from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.queue.envelope import EventEnvelope

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_CONSUMIDOR]"


def consumer_group_contabilidad() -> str:
    return getattr(
        settings,
        "CONTABILIDAD_EVENTS_CONSUMER_GROUP",
        "contabilidad_workers",
    )


def consumer_name_contabilidad() -> str:
    custom = getattr(settings, "CONTABILIDAD_EVENTS_CONSUMER_NAME", None)
    if custom:
        return str(custom).strip()
    import socket

    return f"ctb-{socket.gethostname()}"


class ContabilidadEventConsumerService:
    """Lee el stream de contabilidad y delega según ``event_type``."""

    @classmethod
    def ensure_group(cls) -> None:
        stream = stream_contabilidad()
        EventConsumer.ensure_group(stream, consumer_group_contabilidad())

    @classmethod
    def handle_envelope(cls, envelope: EventEnvelope) -> None:
        close_old_connections()
        try:
            if envelope.event_type == EVENT_CONTABILIZAR_DOCUMENTO:
                ContabilizarDocumentoService.procesar_envelope(envelope)
            elif envelope.event_type == EVENT_REVERTIR_CONTABILIDAD:
                RevertirContabilidadService.procesar_envelope(envelope)
            else:
                logger.warning(
                    "%s event_type ignorado: %s",
                    LOG_PREFIX,
                    envelope.event_type,
                )
        except ContabilizarDocumentoReglaError:
            return
        except ContabilizarDocumentoError:
            raise
        finally:
            close_old_connections()

    @classmethod
    def process_batch(
        cls,
        *,
        count: int | None = None,
        block_ms: int | None = None,
    ) -> int:
        stream = stream_contabilidad()
        group = consumer_group_contabilidad()
        consumer = consumer_name_contabilidad()
        cls.ensure_group()

        if count is None:
            count = int(getattr(settings, "CONTABILIDAD_EVENTS_BATCH_SIZE", 10))
        if block_ms is None:
            block_ms = int(getattr(settings, "REDIS_EVENTS_CONSUMER_BLOCK_MS", 5000))

        def _handler(envelope: EventEnvelope) -> None:
            cls.handle_envelope(envelope)

        return EventConsumer.process_batch(
            stream,
            group,
            consumer,
            _handler,
            count=count,
            block_ms=block_ms,
        )
