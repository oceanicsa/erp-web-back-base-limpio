"""Consulta y reintento manual de eventos de cola de contabilización (HU-CTB-002 F7)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.errors.errores_evento_cola_contabilidad import (
    EventoColaContabilidadEstadoInvalidoError,
    EventoColaContabilidadNoEncontradoError,
    EventoColaContabilidadPermissionError,
    EventoColaContabilidadSinEmpresaError,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.evento_cola_referencia_service import (
    AYUDA_FILTROS_EVENTO_COLA,
    resolver_referencia_ids_por_valor,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.utils.plan_modulo import _resolver_empresa_id
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices as EstadoCxcChoices
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import (
    EstadoInterfazContabilidadChoices as EstadoCxpChoices,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices as EstadoInvChoices,
)
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices as EstadoPosChoices,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

AYUDA_FILTROS_EVENTO_COLA = AYUDA_FILTROS_EVENTO_COLA
_PERM_VIEW = "contabilidad.view_documentoct"
_PERM_CHANGE = "contabilidad.change_documentoct"
_MAX_LISTADO = 100


class EventoColaContabilidadService:
    """API de observabilidad y reintento sobre ``EventoCola`` (dominio contabilidad)."""

    @classmethod
    def _validar_permiso(cls, user: AbstractUser, codename: str, accion: str) -> None:
        if not user or not user.is_authenticated:
            raise EventoColaContabilidadPermissionError(accion)
        if not user.has_perm(codename):
            raise EventoColaContabilidadPermissionError(accion)

    @classmethod
    def _tenant_usuario(cls, user: AbstractUser) -> int:
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise EventoColaContabilidadSinEmpresaError()
        return int(empresa_id)

    @classmethod
    def _qs_base(cls, user: AbstractUser) -> QuerySet[EventoCola]:
        cls._validar_permiso(user, _PERM_VIEW, "consultar")
        tenant_id = cls._tenant_usuario(user)
        return EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            tenant_id=tenant_id,
        )

    @classmethod
    def listar(cls, user: AbstractUser, query_params: dict) -> QuerySet[EventoCola]:
        qs = cls._qs_base(user)
        origen = (query_params.get("origen") or "").strip()
        if origen:
            qs = qs.filter(origen=origen)
        qs = cls._filtrar_referencia(qs, query_params)
        estado = query_params.get("estado")
        if estado not in (None, ""):
            qs = qs.filter(estado=int(estado))
        correlation_id = (query_params.get("correlation_id") or "").strip()
        if correlation_id:
            qs = qs.filter(correlation_id__icontains=correlation_id)
        try:
            limite = int(query_params.get("limite") or 50)
        except (TypeError, ValueError):
            limite = 50
        limite = max(1, min(limite, _MAX_LISTADO))
        return qs.order_by("-created_at")[:limite]

    @classmethod
    def _filtrar_referencia(
        cls,
        qs: QuerySet[EventoCola],
        query_params: dict,
    ) -> QuerySet[EventoCola]:
        valor = (
            query_params.get("numero_referencia")
            or query_params.get("referencia_id")
            or ""
        )
        if valor in (None, ""):
            return qs
        origen = (query_params.get("origen") or "").strip() or None
        prefijo = (query_params.get("prefijo") or "").strip() or None
        referencia_ids = resolver_referencia_ids_por_valor(
            valor,
            origen=origen,
            prefijo=prefijo,
        )
        if not referencia_ids:
            return qs.none()
        return qs.filter(referencia_id__in=referencia_ids)

    @classmethod
    def obtener(cls, user: AbstractUser, evento_id: int) -> EventoCola:
        evento = cls._qs_base(user).filter(pk=evento_id).first()
        if evento is None:
            raise EventoColaContabilidadNoEncontradoError()
        return evento

    @classmethod
    def reintentar_publicacion(
        cls, user: AbstractUser, evento_id: int
    ) -> dict[str, Any]:
        cls._validar_permiso(user, _PERM_CHANGE, "reintentar publicación")
        evento = cls.obtener(user, evento_id)
        if evento.estado != EstadoEventoColaChoices.PUBLICACION_FALLIDA:
            raise EventoColaContabilidadEstadoInvalidoError(
                "Solo se puede reintentar publicación en eventos con fallo Redis.",
                solution="Use reintentar procesamiento si el evento ya está publicado.",
            )
        resultado = EventOutboxService.reintentar_publicacion(evento.pk)
        evento.refresh_from_db()
        return {
            "message": "Reintento de publicación ejecutado.",
            "data": {
                "evento_id": evento.pk,
                "reintentado": resultado.get("reintentado"),
                "estado": evento.estado,
                "estado_desc": evento.get_estado_display(),
            },
        }

    @classmethod
    def reintentar_procesamiento(
        cls, user: AbstractUser, evento_id: int
    ) -> dict[str, Any]:
        cls._validar_permiso(user, _PERM_CHANGE, "reintentar contabilización")
        evento = cls.obtener(user, evento_id)
        if evento.estado == EstadoEventoColaChoices.COMPLETADO:
            raise EventoColaContabilidadEstadoInvalidoError(
                "El evento ya fue procesado correctamente.",
                solution="No es necesario reintentar; consulte el DocumentoCt generado.",
            )
        if evento.estado == EstadoEventoColaChoices.PUBLICACION_FALLIDA:
            raise EventoColaContabilidadEstadoInvalidoError(
                "El evento no llegó a Redis.",
                solution="Use primero reintentar publicación.",
            )
        if evento.estado == EstadoEventoColaChoices.PENDIENTE_PUBLICAR:
            raise EventoColaContabilidadEstadoInvalidoError(
                "El evento aún no fue publicado en la cola.",
                solution="Espere a que termine la transacción o reintente publicación.",
            )

        if evento.event_type != EVENT_REVERTIR_CONTABILIDAD:
            cls._marcar_origen_en_proceso(evento)
        EventoCola.objects.filter(pk=evento.pk).update(
            estado=EstadoEventoColaChoices.PUBLICADO,
            ultimo_error="",
        )
        envelope = EventEnvelope.create(
            evento.event_type,
            tenant_id=evento.tenant_id,
            payload=evento.payload,
            correlation_id=evento.correlation_id,
        )
        if evento.event_type == EVENT_REVERTIR_CONTABILIDAD:
            resultado = RevertirContabilidadService.procesar_envelope(envelope)
        else:
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)
        evento.refresh_from_db()
        return {
            "message": "Reintento de contabilización ejecutado.",
            "data": {
                "evento_id": evento.pk,
                "estado": evento.estado,
                "estado_desc": evento.get_estado_display(),
                "procesamiento": resultado,
            },
        }

    @classmethod
    def _marcar_origen_en_proceso(cls, evento: EventoCola) -> None:
        ref_id = evento.referencia_id
        if not ref_id:
            return
        origen = evento.origen
        if origen == ORIGEN_INVENTORY:
            Documento.objects.filter(
                pk=ref_id,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(estado_interfaz_contabilidad=EstadoInvChoices.EN_PROCESO)
        elif origen == ORIGEN_CXC:
            ReciboCaja.objects.filter(
                pk=ref_id,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(estado_interfaz_contabilidad=EstadoCxcChoices.EN_PROCESO)
        elif origen == ORIGEN_CXP:
            EgresoPago.objects.filter(
                pk=ref_id,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(estado_interfaz_contabilidad=EstadoCxpChoices.EN_PROCESO)
        elif origen == ORIGEN_POS:
            payload = evento.payload or {}
            tipo_recibo_pos = payload.get("tipo_recibo_pos")
            if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
                PosReciboIngreso.objects.filter(
                    pk=ref_id,
                    estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
                ).update(estado_interfaz_contabilidad=EstadoPosChoices.EN_PROCESO)
            elif tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
                PosReciboEgreso.objects.filter(
                    pk=ref_id,
                    estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
                ).update(estado_interfaz_contabilidad=EstadoPosChoices.EN_PROCESO)
