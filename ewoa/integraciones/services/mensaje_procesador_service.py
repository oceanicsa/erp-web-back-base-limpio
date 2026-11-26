"""
Procesamiento de mensajes del buzón (worker Redis).
"""

from __future__ import annotations

import logging
import socket
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ewoa.core.queue.exceptions import EventQueueConsumeError
from ewoa.integraciones.constants import (
    BLOQUEO_PROCESO_MINUTOS,
    MAX_INTENTOS_TRANSITORIOS,
    REINTENTO_MINUTOS,
)
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionNegocioError,
    IntegracionPermisoError,
    IntegracionTransitorioError,
)
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.evento import IntegracionEvento
from ewoa.integraciones.models.mensaje import (
    EstadoIntegracionMensaje,
    IntegracionMensaje,
)
from ewoa.integraciones.services.cola_integracion import publicar_entregar_webhook
from ewoa.integraciones.services.handlers import obtener_handler
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.pos_qr.services.tenant_context import get_empresa_from_admin

logger = logging.getLogger(__name__)
LOG_PREFIX = "[INTEGRACION_WORKER]"


def _worker_id() -> str:
    return f"int-{socket.gethostname()}"


class IntegracionMensajeProcesadorService:
    @classmethod
    def _mensajes_qs(cls, db_alias: str):
        return IntegracionMensaje.objects.using(db_alias)

    @classmethod
    def procesar_mensaje_por_id(cls, tenant_id: int, mensaje_id: str) -> None:
        empresa = get_empresa_from_admin(tenant_id)
        if empresa is None:
            logger.warning("%s empresa %s no encontrada", LOG_PREFIX, tenant_id)
            return
        db_alias = alias_bd_empresa(tenant_id)
        try:
            mid = uuid.UUID(str(mensaje_id))
        except ValueError:
            logger.warning("%s mensaje_id inválido: %s", LOG_PREFIX, mensaje_id)
            return

        mensaje = cls._reclamar_por_id(mid, db_alias)
        if mensaje is None:
            pendiente = (
                cls._mensajes_qs(db_alias)
                .filter(
                    id=mid,
                    estado__in=(
                        EstadoIntegracionMensaje.PENDIENTE,
                        EstadoIntegracionMensaje.EN_PROCESO,
                    ),
                )
                .exists()
            )
            if pendiente:
                raise EventQueueConsumeError(
                    f"mensaje {mid} aún no reclamable; se reintentará desde Redis"
                )
            return
        cls._procesar_uno(mensaje, tenant_id=tenant_id, db_alias=db_alias)

    @classmethod
    def reclamar_y_procesar_lote(cls, tenant_id: int, limite: int = 5) -> int:
        empresa = get_empresa_from_admin(tenant_id)
        if empresa is None:
            return 0
        db_alias = alias_bd_empresa(tenant_id)
        procesados = 0
        for _ in range(limite):
            mensaje = cls._reclamar_pendiente(db_alias)
            if mensaje is None:
                break
            cls._procesar_uno(mensaje, tenant_id=tenant_id, db_alias=db_alias)
            procesados += 1
        return procesados

    @classmethod
    def _reclamar_pendiente(cls, db_alias: str) -> IntegracionMensaje | None:
        ahora = timezone.now()
        with transaction.atomic(using=db_alias):
            candidato = (
                cls._mensajes_qs(db_alias)
                .select_for_update(skip_locked=True)
                .filter(
                    Q(
                        estado=EstadoIntegracionMensaje.PENDIENTE,
                        proximo_intento__lte=ahora,
                    )
                    | Q(
                        estado=EstadoIntegracionMensaje.EN_PROCESO,
                        bloqueado_hasta__lte=ahora,
                    )
                )
                .order_by("recibido_en")
                .first()
            )
            if candidato is None:
                return None
            return cls._marcar_reclamado(candidato, ahora, db_alias)

    @classmethod
    def _reclamar_por_id(
        cls, mid: uuid.UUID, db_alias: str
    ) -> IntegracionMensaje | None:
        ahora = timezone.now()
        with transaction.atomic(using=db_alias):
            candidato = (
                cls._mensajes_qs(db_alias)
                .select_for_update(skip_locked=True)
                .filter(id=mid)
                .first()
            )
            if candidato is None:
                return None
            if candidato.estado in (
                EstadoIntegracionMensaje.APLICADO,
                EstadoIntegracionMensaje.RECHAZADO,
                EstadoIntegracionMensaje.CANCELADO,
            ):
                return None
            if candidato.estado == EstadoIntegracionMensaje.EN_PROCESO:
                if candidato.bloqueado_hasta and candidato.bloqueado_hasta > ahora:
                    return None
            elif candidato.estado == EstadoIntegracionMensaje.PENDIENTE:
                if candidato.proximo_intento > ahora:
                    return None
            else:
                return None
            return cls._marcar_reclamado(candidato, ahora, db_alias)

    @classmethod
    def _marcar_reclamado(
        cls, candidato: IntegracionMensaje, ahora, db_alias: str
    ) -> IntegracionMensaje:
        candidato.estado = EstadoIntegracionMensaje.EN_PROCESO
        candidato.bloqueado_por = _worker_id()
        candidato.bloqueado_hasta = ahora + timedelta(minutes=BLOQUEO_PROCESO_MINUTOS)
        candidato.intentos = candidato.intentos + 1
        candidato.iniciado_en = ahora
        candidato.save(
            using=db_alias,
            update_fields=[
                "estado",
                "bloqueado_por",
                "bloqueado_hasta",
                "intentos",
                "iniciado_en",
            ],
        )
        return candidato

    @classmethod
    def _procesar_uno(
        cls,
        mensaje: IntegracionMensaje,
        *,
        tenant_id: int,
        db_alias: str = "default",
    ) -> None:
        handler = obtener_handler(mensaje.operacion)
        if handler is None:
            cls._marcar_rechazado(
                mensaje,
                "INTEGRACION_OPERACION_DESCONOCIDA",
                f"Operación no registrada: {mensaje.operacion}",
                tenant_id=tenant_id,
                db_alias=db_alias,
            )
            return

        try:
            # Tenant y default en conexiones distintas: no envolver el handler en
            # atomic() de default; si el tenant falla no debe abortar default.
            resultado = handler.aplicar(mensaje, empresa_id=tenant_id)
        except (IntegracionNegocioError, IntegracionPermisoError) as exc:
            cls._marcar_rechazado(
                mensaje,
                exc.code,
                exc.message,
                tenant_id=tenant_id,
                db_alias=db_alias,
            )
            return
        except IntegracionTransitorioError as exc:
            cls._programar_reintento(
                mensaje, exc.message, tenant_id=tenant_id, db_alias=db_alias
            )
            return
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("%s error inesperado mensaje=%s", LOG_PREFIX, mensaje.id)
            cls._programar_reintento(
                mensaje, str(exc), tenant_id=tenant_id, db_alias=db_alias
            )
            return

        try:
            with transaction.atomic(using=db_alias):
                cls._persistir_aplicado(mensaje, resultado, db_alias=db_alias)
            transaction.on_commit(
                lambda r=resultado, m=mensaje: cls._encolar_webhook_si_aplica(
                    m,
                    tenant_id=tenant_id,
                    tenant_evento=r,
                ),
                using=db_alias,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception(
                "%s no se pudo persistir mensaje aplicado id=%s",
                LOG_PREFIX,
                mensaje.id,
            )
            cls._programar_reintento(
                mensaje, str(exc), tenant_id=tenant_id, db_alias=db_alias
            )

    @classmethod
    def _persistir_aplicado(
        cls,
        mensaje: IntegracionMensaje,
        resultado: dict,
        *,
        db_alias: str,
    ) -> None:
        ahora = timezone.now()
        mensaje.estado = EstadoIntegracionMensaje.APLICADO
        mensaje.resultado_tipo = str(resultado.get("tipo") or "")
        mensaje.resultado_id = resultado.get("recurso_id") or resultado.get(
            "documento_id"
        )
        mensaje.resultado_extra = {
            k: v for k, v in resultado.items() if k not in ("tipo", "documento_id")
        }
        mensaje.finalizado_en = ahora
        mensaje.error_codigo = ""
        mensaje.error_detalle = ""
        mensaje.bloqueado_por = ""
        mensaje.bloqueado_hasta = None
        mensaje.save(
            using=db_alias,
            update_fields=[
                "estado",
                "resultado_tipo",
                "resultado_id",
                "resultado_extra",
                "finalizado_en",
                "error_codigo",
                "error_detalle",
                "bloqueado_por",
                "bloqueado_hasta",
            ],
        )

    @classmethod
    def _encolar_webhook_si_aplica(
        cls,
        mensaje: IntegracionMensaje,
        *,
        tenant_id: int,
        tenant_evento: dict,
    ) -> None:
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=mensaje.cliente_id, activo=True)
            .first()
        )
        if cliente is None or not cliente.webhook_url:
            return
        if not cliente.webhook_suscribe_aplicado:
            return

        cuerpo = {
            "tipo": "mensaje.aplicado",
            "mensaje_id": str(mensaje.id),
            "llave_idempotencia": mensaje.llave_idempotencia,
            "operacion": mensaje.operacion,
            "resultado": tenant_evento,
        }
        evento = IntegracionEvento.objects.create(
            mensaje=mensaje,
            tipo="mensaje.aplicado",
            cuerpo=cuerpo,
            proximo_intento=timezone.now(),
        )
        publicar_entregar_webhook(
            tenant_id=tenant_id,
            evento_id=str(evento.id),
        )

    @classmethod
    def _encolar_webhook_rechazado_si_aplica(
        cls,
        mensaje: IntegracionMensaje,
        *,
        tenant_id: int,
        code: str,
        detalle: str,
    ) -> None:
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=mensaje.cliente_id, activo=True)
            .first()
        )
        if cliente is None or not cliente.webhook_url:
            return
        if not cliente.webhook_suscribe_rechazado:
            return

        cuerpo = {
            "tipo": "mensaje.rechazado",
            "mensaje_id": str(mensaje.id),
            "llave_idempotencia": mensaje.llave_idempotencia,
            "operacion": mensaje.operacion,
            "error_codigo": code,
            "error_detalle": detalle,
        }
        evento = IntegracionEvento.objects.create(
            mensaje=mensaje,
            tipo="mensaje.rechazado",
            cuerpo=cuerpo,
            proximo_intento=timezone.now(),
        )
        publicar_entregar_webhook(
            tenant_id=tenant_id,
            evento_id=str(evento.id),
        )

    @classmethod
    def _marcar_rechazado(  # pylint: disable=too-many-arguments
        cls,
        mensaje: IntegracionMensaje,
        code: str,
        detalle: str,
        *,
        tenant_id: int | None = None,
        db_alias: str = "default",
    ):
        ahora = timezone.now()
        with transaction.atomic(using=db_alias):
            mensaje.estado = EstadoIntegracionMensaje.RECHAZADO
            mensaje.error_codigo = code[:64]
            mensaje.error_detalle = detalle[:4000]
            mensaje.finalizado_en = ahora
            mensaje.bloqueado_por = ""
            mensaje.bloqueado_hasta = None
            mensaje.save(
                using=db_alias,
                update_fields=[
                    "estado",
                    "error_codigo",
                    "error_detalle",
                    "finalizado_en",
                    "bloqueado_por",
                    "bloqueado_hasta",
                ],
            )
            if tenant_id is not None:
                cls._encolar_webhook_rechazado_si_aplica(
                    mensaje,
                    tenant_id=tenant_id,
                    code=code,
                    detalle=detalle,
                )

    @classmethod
    def _programar_reintento(
        cls,
        mensaje: IntegracionMensaje,
        detalle: str,
        *,
        tenant_id: int,
        db_alias: str = "default",
    ) -> None:
        intento_idx = min(mensaje.intentos, MAX_INTENTOS_TRANSITORIOS) - 1
        if intento_idx >= MAX_INTENTOS_TRANSITORIOS - 1:
            cls._marcar_rechazado(
                mensaje,
                "INTEGRACION_REINTENTOS_AGOTADOS",
                detalle,
                tenant_id=tenant_id,
                db_alias=db_alias,
            )
            return
        minutos = REINTENTO_MINUTOS[intento_idx]
        mensaje.estado = EstadoIntegracionMensaje.PENDIENTE
        mensaje.proximo_intento = timezone.now() + timedelta(minutes=minutos)
        mensaje.error_detalle = detalle[:4000]
        mensaje.bloqueado_por = ""
        mensaje.bloqueado_hasta = None
        mensaje.save(
            using=db_alias,
            update_fields=[
                "estado",
                "proximo_intento",
                "error_detalle",
                "bloqueado_por",
                "bloqueado_hasta",
            ],
        )
