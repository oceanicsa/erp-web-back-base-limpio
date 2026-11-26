"""
Contabilización síncrona de un documento de inventario desde el historial.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from rest_framework.exceptions import APIException

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    EN_PROCESO,
    ESTADOS_REENCOLABLES_CONTABILIDAD,
    INTERFAZADO,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    MOMENTO_MANUAL,
    ORIGEN_INVENTORY,
    payload_usuario_disparador,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.mensajes_error_contabilidad import (
    contabilidad_api_a_regla,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_requiere_interfaz_contabilidad,
    documento_tiene_detalle_contabilizable,
    payload_estado_contabilizacion,
)


class ContabilizarDocumentoManualError(APIException):
    """Error de la contabilización manual.

    El cuerpo incluye ``mensaje``.
    """

    status_code = 400
    default_code = "CTB_MANUAL"

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "CTB_MANUAL",
    ) -> None:
        super().__init__(
            detail={
                "message": message,
                "mensaje": message,
                "errors": [
                    {
                        "code": code,
                        "message": message,
                        "field": "documento",
                    }
                ],
            },
            code=code,
        )
        self.status_code = status_code


def _modulo_contabilidad_activo(user) -> bool:
    return empresa_tiene_modulo_contabilidad_para_usuario(user)


def _mensaje_excepcion(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, ContabilizarDocumentoError):
        return exc.code, exc.message
    if isinstance(exc, ContabilidadError):
        regla = contabilidad_api_a_regla(exc)
        return regla.code, regla.message
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        errores = detail.get("errors") or []
        if errores and isinstance(errores[0], dict):
            code = str(errores[0].get("code") or "CTB_MANUAL")
            texto = errores[0].get("message") or detail.get("message") or exc
            return code, str(texto)
        if detail.get("message"):
            return "CTB_MANUAL", str(detail["message"])
    return "CTB_MANUAL", str(exc)


class ContabilizarDocumentoManualService:
    """
    Valida, bloquea y contabiliza un documento en el request HTTP.
    """

    @classmethod
    def ejecutar(cls, user, documento_id: int) -> dict[str, Any]:
        error_regla: Exception | None = None
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_MANUAL_EMPRESA",
            )
        cls._intentar_cerrar_factura_separado_en_edicion(user, documento_id)
        envelope: EventEnvelope | None = None
        evento: EventoCola | None = None
        with transaction.atomic(using=db_alias):
            documento = cls._bloquear(documento_id)
            cls._validar_previo(user, documento)
            if documento.estado_interfaz_contabilidad == INTERFAZADO:
                raise ContabilizarDocumentoManualError(
                    "El movimiento ya está contabilizado.",
                    status_code=409,
                    code="CTB_MANUAL_YA",
                )
            existente = (
                DocumentoCt.objects.filter(
                    documento_inv_origen_id=documento.pk,
                    anulado=False,
                )
                .only("pk")
                .first()
            )
            if existente is not None:
                Documento.objects.filter(pk=documento.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.INTERFAZADO
                    ),
                )
                cls._asegurar_evento_manual_completado(
                    int(empresa_id),
                    documento.pk,
                    user,
                )
                return cls._respuesta(
                    documento.pk,
                    existente.pk,
                    idempotente=True,
                )

            envelope, evento = cls._preparar_evento_manual(
                user,
                documento.pk,
                int(empresa_id),
            )
            cls._marcar_en_proceso(documento)
            EventOutboxService.marcar_procesando(evento.pk)
            servicio = ContabilizarDocumentoService
            try:
                with transaction.atomic(using=db_alias):
                    resultado = servicio.contabilizar_documento_inventario(
                        documento,
                        evento,
                    )
            except Exception as exc:  # pylint: disable=broad-exception-caught
                # Regla CTBEVT_*, periodo, y errores inesperados → 400 + PENDIENTE
                # (antes Exception no capturada → 500 y doc podía quedar EN_PROCESO).
                Documento.objects.filter(pk=documento.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
                    ),
                )
                EventOutboxService.marcar_error(
                    evento.pk,
                    _mensaje_excepcion(exc)[1],
                )
                error_regla = exc
            else:
                EventOutboxService.marcar_completado(evento.pk)
                if envelope is not None:
                    ContabilizarDocumentoService._notificar_exito_si_aplica(
                        envelope,
                        resultado,
                        db_alias,
                    )
                documento.refresh_from_db()
                if not resultado.get("procesado", True):
                    return cls._respuesta_no_contabilizado(
                        documento,
                        por_revisar_ia=bool(resultado.get("por_revisar")),
                        evento_cola_id=evento.pk,
                    )
                return cls._respuesta(
                    documento.pk,
                    resultado.get("documento_ct_id"),
                    idempotente=bool(resultado.get("idempotente")),
                    evento_cola_id=evento.pk,
                )

        if error_regla is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo contabilizar el movimiento.",
            )
        code, mensaje = _mensaje_excepcion(error_regla)
        raise ContabilizarDocumentoManualError(
            mensaje,
            status_code=400,
            code=code,
        )

    @staticmethod
    def _bloquear(documento_id: int) -> Documento:
        documento = (
            Documento.objects.select_for_update(of=("self",))
            .select_related(
                "tipo_de_documento",
                "forma_de_pago",
                "usuario",
                "factura_origen__tipo_de_documento",
            )
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el documento.",
                status_code=404,
                code="CTB_MANUAL_404",
            )
        return documento

    @staticmethod
    def _validar_previo(user, documento: Documento) -> None:
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )

        if TipoDocumentoConstants.es_clase_separado(
            documento.tipo_de_documento.clase_documento
        ):
            raise ContabilizarDocumentoManualError(
                "El separado no se contabiliza; contabilice la factura de venta "
                "generada.",
                code="CTB_MANUAL_SEPARADO",
            )
        if documento.en_estado_edicion():
            if ContabilizarDocumentoManualService._es_factura_vinculada_separado(
                documento
            ):
                ContabilizarDocumentoManualService._cerrar_edicion_si_factura_separado(
                    user,
                    documento,
                )
        if documento.en_estado_edicion():
            raise ContabilizarDocumentoManualError(
                "El documento está en edición. Ciérrelo antes de contabilizar.",
                code="CTB_MANUAL_EDICION",
            )
        if not documento_requiere_interfaz_contabilidad(documento):
            raise ContabilizarDocumentoManualError(
                "El tipo de documento no tiene interfaz a contabilidad.",
                code="CTB_MANUAL_MODO",
            )
        if documento.esta_anulado():
            raise ContabilizarDocumentoManualError(
                "El documento está anulado.",
                code="CTB_MANUAL_ANULADO",
            )
        if not documento_tiene_detalle_contabilizable(documento):
            raise ContabilizarDocumentoManualError(
                "El documento no tiene detalle contabilizable.",
                code="CTB_MANUAL_DETALLE",
            )
        if not _modulo_contabilidad_activo(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_MANUAL_MODULO",
            )

    @classmethod
    def _intentar_cerrar_factura_separado_en_edicion(
        cls, user, documento_id: int
    ) -> None:
        documento = (
            Documento.objects.filter(pk=documento_id)
            .select_related("tipo_de_documento")
            .first()
        )
        if documento is None or not documento.en_estado_edicion():
            return
        if not cls._es_factura_vinculada_separado(documento):
            return
        cls._cerrar_edicion_si_factura_separado(user, documento)

    @staticmethod
    def _es_factura_vinculada_separado(documento: Documento) -> bool:
        from ewoa.inventory.models.documentos import DocumentoPago

        if Documento.objects.filter(
            documento_factura_separado_id=documento.pk
        ).exists():
            return True
        return DocumentoPago.objects.filter(
            documento_id=documento.pk,
            es_aplicacion_abono_separado=True,
        ).exists()

    @staticmethod
    def _mensaje_error_documento(exc: Exception) -> str:
        detail = getattr(exc, "detail", None)
        if isinstance(detail, dict):
            errores = detail.get("errors") or []
            if errores and isinstance(errores[0], dict):
                msg = errores[0].get("message")
                if msg:
                    return str(msg)
            if detail.get("message"):
                return str(detail["message"])
        mensaje = getattr(exc, "mensaje", None)
        if mensaje:
            return str(mensaje)
        return str(exc)

    @staticmethod
    def _cerrar_edicion_si_factura_separado(user, documento: Documento) -> None:
        from ewoa.inventory.errors.errores_documento import DocumentoError
        from ewoa.inventory.services.documento_services import DocumentoService

        try:
            DocumentoService.cerrar_edicion(user, documento.pk)
            documento.refresh_from_db()
        except DocumentoError as exc:
            raise ContabilizarDocumentoManualError(
                ContabilizarDocumentoManualService._mensaje_error_documento(exc),
                code="CTB_MANUAL_EDICION",
            ) from exc

    @staticmethod
    def _correlation_id_manual(documento_id: int) -> str:
        return f"inv-doc-{documento_id}-{MOMENTO_MANUAL}"

    @classmethod
    def _preparar_evento_manual(
        cls,
        user,
        documento_id: int,
        empresa_id: int,
    ) -> tuple[EventEnvelope, EventoCola]:
        correlation_id = cls._correlation_id_manual(documento_id)
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": documento_id,
                "momento": MOMENTO_MANUAL,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        stream = stream_contabilidad()
        evento = EventOutboxService.registrar_local_publicado(
            stream,
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_INVENTORY,
            referencia_id=documento_id,
        )
        if evento.estado == EstadoEventoColaChoices.COMPLETADO:
            raise ContabilizarDocumentoManualError(
                "El movimiento ya está contabilizado.",
                status_code=409,
                code="CTB_MANUAL_YA",
            )
        return envelope, evento

    @classmethod
    def _asegurar_evento_manual_completado(
        cls,
        empresa_id: int,
        documento_id: int,
        user,
    ) -> EventoCola:
        correlation_id = cls._correlation_id_manual(documento_id)
        existente = EventOutboxService.buscar_por_correlation(
            empresa_id,
            correlation_id,
        )
        if existente is not None:
            if existente.estado != EstadoEventoColaChoices.COMPLETADO:
                EventOutboxService.marcar_completado(existente.pk)
            return existente

        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": documento_id,
                "momento": MOMENTO_MANUAL,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        evento = EventOutboxService.registrar_local_publicado(
            stream_contabilidad(),
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_INVENTORY,
            referencia_id=documento_id,
        )
        EventOutboxService.marcar_completado(evento.pk)
        return evento

    @staticmethod
    def _marcar_en_proceso(documento: Documento) -> None:
        estados_ok = ESTADOS_REENCOLABLES_CONTABILIDAD | {EN_PROCESO}
        updated = Documento.objects.filter(
            pk=documento.pk,
            estado_interfaz_contabilidad__in=estados_ok,
        ).update(
            estado_interfaz_contabilidad=(EstadoInterfazContabilidadChoices.EN_PROCESO),
        )
        if updated:
            documento.estado_interfaz_contabilidad = (
                EstadoInterfazContabilidadChoices.EN_PROCESO
            )
            return
        raise ContabilizarDocumentoManualError(
            "El movimiento ya se está contabilizando.",
            status_code=409,
            code="CTB_MANUAL_PROCESO",
        )

    @staticmethod
    def _respuesta_no_contabilizado(
        documento: Documento,
        *,
        por_revisar_ia: bool,
        evento_cola_id: int | None = None,
    ) -> dict[str, Any]:
        payload = payload_estado_contabilizacion(documento)
        if por_revisar_ia:
            mensaje = (
                "El asistente contable no generó el asiento. "
                "Revise la cola «Por revisar» o intente de nuevo."
            )
        else:
            mensaje = "El movimiento no quedó contabilizado."
        data: dict[str, Any] = {
            "documento_id": documento.pk,
            "documento_ct_id": None,
            "idempotente": False,
            "por_revisar_ia": por_revisar_ia,
            **payload,
        }
        if evento_cola_id is not None:
            data["evento_cola_id"] = evento_cola_id
        return {
            "message": mensaje,
            "mensaje": mensaje,
            "data": data,
        }

    @staticmethod
    def _respuesta(
        documento_id: int,
        documento_ct_id: int | None,
        *,
        idempotente: bool,
        evento_cola_id: int | None = None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "documento_id": documento_id,
            "documento_ct_id": documento_ct_id,
            "estado_contabilizacion": "contabilizado",
            "estado_contabilizacion_desc": "Contabilizado",
            "puede_contabilizar": False,
            "idempotente": idempotente,
        }
        if evento_cola_id is not None:
            data["evento_cola_id"] = evento_cola_id
        return {
            "message": "Movimiento contabilizado.",
            "mensaje": "Movimiento contabilizado.",
            "data": data,
        }
