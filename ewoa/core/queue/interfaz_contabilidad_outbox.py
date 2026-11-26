"""Encolado contable tolerante a fallos — no interrumpe pagar/cerrar/crear."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from django.db import transaction

from ewoa.contabilidad.constants.eventos_contabilidad import stream_contabilidad
from ewoa.contabilidad.services.notificacion_contabilidad_service import (
    notificar_fallo_encolado_contabilidad,
)
from ewoa.core.middleware import get_current_db_name
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.outbox import EventOutboxService

logger = logging.getLogger(__name__)


def encolar_contabilidad_on_commit_seguro(
    *,
    log_prefix: str,
    origen: str,
    referencia_id: int,
    correlation_id: str,
    envelope: EventEnvelope,
    marcar_en_proceso: Callable[[], bool],
    revertir_estado_interfaz: Callable[[], None],
    log_mensaje: str,
    log_args: tuple[Any, ...] = (),
    respuesta_ok: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Marca en proceso, registra outbox y publica tras commit.

    Si algo falla, revierte el estado de interfaz, guarda el error en
    ``EventoCola`` y devuelve ``encolado=False`` sin propagar la excepción.
    """
    stream = stream_contabilidad()
    base_ok = {
        "aplica": True,
        "encolado": True,
        "correlation_id": correlation_id,
        "stream": stream,
    }
    if respuesta_ok:
        base_ok.update(respuesta_ok)

    try:
        if not marcar_en_proceso():
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "estado_interfaz_race",
            }

        evento_cola = EventOutboxService.registrar_y_publicar_on_commit(
            stream,
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=origen,
            referencia_id=referencia_id,
        )
        logger.info(
            log_mensaje,
            *log_args,
            stream,
            evento_cola.pk,
        )
        base_ok["evento_cola_id"] = evento_cola.pk
        return base_ok
    except Exception as exc:
        error_msg = str(exc)
        logger.exception(
            "%s fallo al encolar correlation_id=%s referencia_id=%s",
            log_prefix,
            correlation_id,
            referencia_id,
        )
        revertir_estado_interfaz()
        evento = EventOutboxService.registrar_fallo_encolado(
            stream=stream,
            envelope=envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=origen,
            referencia_id=referencia_id,
            error=exc,
        )
        evento_id = getattr(evento, "pk", None)
        tenant_id = envelope.tenant_id
        db_alias = get_current_db_name()

        def _notificar_fallo_encolado() -> None:
            payload = envelope.payload or {}
            notificar_fallo_encolado_contabilidad(
                empresa_id=tenant_id,
                origen=origen,
                documento_id=referencia_id,
                error=error_msg,
                evento_cola_id=evento_id,
                db_alias=db_alias,
                usuario_disparador_id=payload.get("usuario_disparador_id"),
            )

        transaction.on_commit(_notificar_fallo_encolado)
        return {
            "aplica": True,
            "encolado": False,
            "motivo": "error_encolado",
            "error": str(exc),
            "correlation_id": correlation_id,
            "stream": stream,
            "evento_cola_id": getattr(evento, "pk", None),
        }


def encolar_reversion_contabilidad_on_commit_seguro(
    *,
    log_prefix: str,
    origen: str,
    referencia_id: int,
    correlation_id: str,
    envelope: EventEnvelope,
    log_mensaje: str,
    log_args: tuple[Any, ...] = (),
    respuesta_ok: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Registra outbox y publica reversión tras commit.

    No modifica ``estado_interfaz_contabilidad`` del origen: el documento ya
    quedó anulado en la misma transacción.
    """
    stream = stream_contabilidad()
    base_ok = {
        "aplica": True,
        "encolado": True,
        "correlation_id": correlation_id,
        "stream": stream,
    }
    if respuesta_ok:
        base_ok.update(respuesta_ok)

    try:
        evento_cola = EventOutboxService.registrar_y_publicar_on_commit(
            stream,
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=origen,
            referencia_id=referencia_id,
        )
        logger.info(
            log_mensaje,
            *log_args,
            stream,
            evento_cola.pk,
        )
        base_ok["evento_cola_id"] = evento_cola.pk
        return base_ok
    except Exception as exc:
        error_msg = str(exc)
        logger.exception(
            "%s fallo al encolar reversión correlation_id=%s referencia_id=%s",
            log_prefix,
            correlation_id,
            referencia_id,
        )
        evento = EventOutboxService.registrar_fallo_encolado(
            stream=stream,
            envelope=envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=origen,
            referencia_id=referencia_id,
            error=exc,
        )
        evento_id = getattr(evento, "pk", None)
        tenant_id = envelope.tenant_id
        db_alias = get_current_db_name()

        def _notificar_fallo_encolado() -> None:
            payload = envelope.payload or {}
            notificar_fallo_encolado_contabilidad(
                empresa_id=tenant_id,
                origen=origen,
                documento_id=referencia_id,
                error=error_msg,
                evento_cola_id=evento_id,
                db_alias=db_alias,
                usuario_disparador_id=payload.get("usuario_disparador_id"),
            )

        transaction.on_commit(_notificar_fallo_encolado)
        return {
            "aplica": True,
            "encolado": False,
            "motivo": "error_encolado",
            "error": str(exc),
            "correlation_id": correlation_id,
            "stream": stream,
            "evento_cola_id": evento_id,
        }
