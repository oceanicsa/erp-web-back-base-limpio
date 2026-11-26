"""Publicación de mensajes al bus Redis (mismo patrón HU-CTB-002)."""

from __future__ import annotations

import uuid

from django.conf import settings

from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.integraciones.constants import EVENT_ENTREGAR_WEBHOOK, EVENT_PROCESAR_MENSAJE


def stream_integraciones() -> str:
    custom = getattr(settings, "REDIS_EVENTS_STREAM_INTEGRACIONES", None)
    if custom:
        return str(custom).strip()
    return f"{settings.REDIS_EVENTS_STREAM_DEFAULT}:integraciones"


def publicar_procesar_mensaje(
    *,
    tenant_id: int,
    mensaje_id: str,
    correlation_id: str | None = None,
) -> None:
    envelope = EventEnvelope.create(
        EVENT_PROCESAR_MENSAJE,
        tenant_id,
        {"mensaje_id": mensaje_id},
        correlation_id=correlation_id or mensaje_id,
    )
    EventOutboxService.registrar_y_publicar_on_commit(
        stream_integraciones(),
        envelope,
        dominio="integraciones",
        origen="pasarela",
        referencia_id=None,
    )


def publicar_procesar_mensaje_reintento(
    *,
    tenant_id: int,
    mensaje_id: str,
) -> None:
    """
    Nueva publicación Redis (correlation distinto).

    El outbox deduplica por ``correlation_id``; un reintento con el mismo id del
    mensaje no vuelve a encolar si el evento ya está PUBLICADO.
    """
    correlation_id = f"{mensaje_id}:retry:{uuid.uuid4()}"
    publicar_procesar_mensaje(
        tenant_id=tenant_id,
        mensaje_id=mensaje_id,
        correlation_id=correlation_id,
    )


def publicar_entregar_webhook(
    *,
    tenant_id: int,
    evento_id: str,
    correlation_id: str | None = None,
) -> None:
    envelope = EventEnvelope.create(
        EVENT_ENTREGAR_WEBHOOK,
        tenant_id,
        {"evento_id": evento_id},
        correlation_id=correlation_id or evento_id,
    )
    EventOutboxService.registrar_y_publicar_on_commit(
        stream_integraciones(),
        envelope,
        dominio="integraciones",
        origen="webhook",
        referencia_id=None,
    )
