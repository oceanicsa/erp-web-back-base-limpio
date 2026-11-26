"""
Persistencia outbox y publicación a Redis tras commit.
"""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.exceptions import EventQueuePublishError
from ewoa.core.queue.publisher import EventPublisher

logger = logging.getLogger(__name__)

LOG_PREFIX = "[EVENT_OUTBOX]"

_ESTADOS_EVENTO_EN_VUELO = (
    EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
    EstadoEventoColaChoices.PUBLICADO,
    EstadoEventoColaChoices.PROCESANDO,
)
_ESTADOS_EVENTO_REENCOLABLE = (
    EstadoEventoColaChoices.ERROR,
    EstadoEventoColaChoices.COMPLETADO,
    EstadoEventoColaChoices.PUBLICACION_FALLIDA,
)


class EventOutboxService:
    """
    Registra eventos en PostgreSQL y los publica en Redis tras commit.
    """

    @classmethod
    def registrar_fallo_encolado(
        cls,
        *,
        stream: str,
        envelope: EventEnvelope,
        dominio: str,
        origen: str,
        referencia_id: int | None,
        error: BaseException | str,
    ) -> EventoCola | None:
        """Persiste un intento fallido de encolar (sin publicar a Redis).

        No interrumpe el flujo de negocio (pagar, cerrar, crear recibo, etc.).
        """
        mensaje = str(error)[:4000]
        payload = dict(envelope.payload or {})
        origen_val = (origen or payload.get("origen") or "").strip()
        ref_id = referencia_id
        if ref_id is None and payload.get("documento_id") is not None:
            ref_id = int(payload["documento_id"])

        try:
            evento, _ = EventoCola.objects.update_or_create(
                tenant_id=envelope.tenant_id,
                correlation_id=envelope.correlation_id,
                defaults={
                    "dominio": str(dominio).strip(),
                    "event_type": envelope.event_type,
                    "stream": stream,
                    "payload": payload,
                    "origen": origen_val,
                    "referencia_id": ref_id,
                    "estado": EstadoEventoColaChoices.PUBLICACION_FALLIDA,
                    "ultimo_error": mensaje,
                    "updated_at": timezone.now(),
                },
            )
            return evento
        except Exception:
            logger.exception(
                "%s no se pudo registrar fallo encolado correlation_id=%s",
                LOG_PREFIX,
                envelope.correlation_id,
            )
            return None

    @classmethod
    def registrar_y_publicar_on_commit(
        cls,
        stream: str,
        envelope: EventEnvelope,
        *,
        dominio: str,
        origen: str = "",
        referencia_id: int | None = None,
    ) -> EventoCola:
        """Crea fila ``PENDIENTE_PUBLICAR`` en la transacción actual y programa
        ``XADD``.

        Args:
            stream: Nombre del stream Redis destino.
            envelope: Sobre del evento.
            dominio: Área de negocio (contabilidad, notificaciones, …).
            origen: Módulo emisor (inventory, cxc, …).
            referencia_id: Id del agregado origen para consultas rápidas.
        """
        if not dominio or not str(dominio).strip():
            raise ValueError("dominio es requerido")

        payload = dict(envelope.payload or {})
        origen_val = (origen or payload.get("origen") or "").strip()
        ref_id = referencia_id
        if ref_id is None and payload.get("documento_id") is not None:
            ref_id = int(payload["documento_id"])

        existente = cls.buscar_por_correlation(
            envelope.tenant_id,
            envelope.correlation_id,
        )
        if existente is not None:
            if existente.estado in _ESTADOS_EVENTO_EN_VUELO:
                cls._programar_publicacion_si_pendiente(existente.pk)
                return existente
            if existente.estado in _ESTADOS_EVENTO_REENCOLABLE:
                EventoCola.objects.filter(pk=existente.pk).update(
                    dominio=str(dominio).strip(),
                    event_type=envelope.event_type,
                    stream=stream,
                    payload=payload,
                    origen=origen_val,
                    referencia_id=ref_id,
                    estado=EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
                    redis_message_id="",
                    publicado_en=None,
                    procesado_en=None,
                    ultimo_error="",
                    updated_at=timezone.now(),
                )
                transaction.on_commit(
                    lambda eid=existente.pk: cls._publicar_evento(eid)
                )
                return EventoCola.objects.get(pk=existente.pk)

        evento = EventoCola.objects.create(
            dominio=str(dominio).strip(),
            event_type=envelope.event_type,
            tenant_id=envelope.tenant_id,
            correlation_id=envelope.correlation_id,
            stream=stream,
            payload=payload,
            origen=origen_val,
            referencia_id=ref_id,
            estado=EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
        )
        transaction.on_commit(lambda: cls._publicar_evento(evento.pk))
        return evento

    @classmethod
    def registrar_local_publicado(
        cls,
        stream: str,
        envelope: EventEnvelope,
        *,
        dominio: str,
        origen: str = "",
        referencia_id: int | None = None,
    ) -> EventoCola:
        """Persiste el evento como PUBLICADO sin enviarlo a Redis.

        Usado cuando el consumidor corre en el mismo request (contabilización manual
        desde historial).
        """
        if not dominio or not str(dominio).strip():
            raise ValueError("dominio es requerido")

        payload = dict(envelope.payload or {})
        origen_val = (origen or payload.get("origen") or "").strip()
        ref_id = referencia_id
        if ref_id is None and payload.get("documento_id") is not None:
            ref_id = int(payload["documento_id"])

        now = timezone.now()
        evento, _ = EventoCola.objects.update_or_create(
            tenant_id=envelope.tenant_id,
            correlation_id=envelope.correlation_id,
            defaults={
                "dominio": str(dominio).strip(),
                "event_type": envelope.event_type,
                "stream": stream,
                "payload": payload,
                "origen": origen_val,
                "referencia_id": ref_id,
                "estado": EstadoEventoColaChoices.PUBLICADO,
                "publicado_en": now,
                "ultimo_error": "",
                "updated_at": now,
            },
        )
        return evento

    @classmethod
    def _programar_publicacion_si_pendiente(cls, evento_id: int) -> None:
        """
        Programa XADD solo si el evento aún no salió a Redis.
        """
        try:
            estado = (
                EventoCola.objects.filter(pk=evento_id)
                .values_list("estado", flat=True)
                .get()
            )
        except EventoCola.DoesNotExist:
            return
        if estado in (
            EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
            EstadoEventoColaChoices.PUBLICACION_FALLIDA,
        ):
            transaction.on_commit(lambda: cls._publicar_evento(evento_id))

    @classmethod
    def _publicar_evento(cls, evento_id: int) -> None:
        try:
            evento = EventoCola.objects.get(pk=evento_id)
        except EventoCola.DoesNotExist:
            logger.error("%s evento_id=%s no encontrado", LOG_PREFIX, evento_id)
            return

        if evento.estado not in (
            EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
            EstadoEventoColaChoices.PUBLICACION_FALLIDA,
        ):
            return

        envelope = EventEnvelope.create(
            evento.event_type,
            tenant_id=evento.tenant_id,
            payload=evento.payload,
            correlation_id=evento.correlation_id,
        )
        maxlen = getattr(settings, "REDIS_EVENTS_STREAM_MAXLEN", 0) or None
        try:
            message_id = EventPublisher.publish(
                evento.stream,
                envelope,
                maxlen=maxlen if maxlen and maxlen > 0 else None,
            )
        except EventQueuePublishError as exc:
            EventoCola.objects.filter(pk=evento.pk).update(
                estado=EstadoEventoColaChoices.PUBLICACION_FALLIDA,
                ultimo_error=str(exc),
                updated_at=timezone.now(),
            )
            logger.exception(
                "%s fallo publicar evento_id=%s correlation_id=%s",
                LOG_PREFIX,
                evento_id,
                evento.correlation_id,
            )
            return

        EventoCola.objects.filter(pk=evento.pk).update(
            estado=EstadoEventoColaChoices.PUBLICADO,
            redis_message_id=message_id,
            publicado_en=timezone.now(),
            ultimo_error="",
            updated_at=timezone.now(),
        )
        logger.info(
            "%s publicado evento_id=%s stream=%s msg_id=%s",
            LOG_PREFIX,
            evento_id,
            evento.stream,
            message_id,
        )

    @classmethod
    def marcar_procesando(cls, evento_id: int) -> bool:
        updated = EventoCola.objects.filter(
            pk=evento_id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        ).update(
            estado=EstadoEventoColaChoices.PROCESANDO,
            updated_at=timezone.now(),
        )
        return bool(updated)

    @classmethod
    def marcar_completado(cls, evento_id: int) -> bool:
        now = timezone.now()
        updated = EventoCola.objects.filter(
            pk=evento_id,
            estado__in=(
                EstadoEventoColaChoices.PUBLICADO,
                EstadoEventoColaChoices.PROCESANDO,
                EstadoEventoColaChoices.ERROR,
            ),
        ).update(
            estado=EstadoEventoColaChoices.COMPLETADO,
            procesado_en=now,
            ultimo_error="",
            updated_at=now,
        )
        return bool(updated)

    @classmethod
    def marcar_error(
        cls,
        evento_id: int,
        mensaje: str,
        *,
        incrementar_intento: bool = True,
    ) -> dict[str, Any]:
        try:
            evento = EventoCola.objects.get(pk=evento_id)
        except EventoCola.DoesNotExist:
            return {"actualizado": False, "motivo": "no_encontrado"}

        intentos = evento.intentos + (1 if incrementar_intento else 0)
        EventoCola.objects.filter(pk=evento_id).update(
            estado=EstadoEventoColaChoices.ERROR,
            intentos=intentos,
            ultimo_error=(mensaje or "")[:4000],
            updated_at=timezone.now(),
        )
        return {"actualizado": True, "intentos": intentos}

    @classmethod
    def reintentar_publicacion(cls, evento_id: int) -> dict[str, Any]:
        """
        Reenvía a Redis un evento con publicación fallida.
        """
        updated = EventoCola.objects.filter(
            pk=evento_id,
            estado=EstadoEventoColaChoices.PUBLICACION_FALLIDA,
        ).update(
            estado=EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
            updated_at=timezone.now(),
        )
        if not updated:
            return {"reintentado": False, "motivo": "estado_no_reintentable"}
        cls._publicar_evento(evento_id)
        evento = EventoCola.objects.get(pk=evento_id)
        return {
            "reintentado": evento.estado == EstadoEventoColaChoices.PUBLICADO,
            "estado": evento.estado,
        }

    @classmethod
    def buscar_por_correlation(
        cls,
        tenant_id: int,
        correlation_id: str,
    ) -> EventoCola | None:
        return EventoCola.objects.filter(
            tenant_id=tenant_id,
            correlation_id=correlation_id,
        ).first()
