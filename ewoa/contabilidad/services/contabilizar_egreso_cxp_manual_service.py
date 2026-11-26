"""
Contabilización síncrona de egresos / notas crédito CxP.
"""

# pylint: disable=protected-access,duplicate-code

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
    INTERFAZADO,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    MOMENTO_MANUAL,
    ORIGEN_CXP,
    payload_usuario_disparador,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    _mensaje_excepcion,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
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
from ewoa.cxp.models.egreso_pago import EgresoPago, EstadoInterfazContabilidadChoices
from ewoa.cxp.utils.interfaz_contabilidad import (
    egreso_cxp_tiene_detalle_contabilizable,
    egreso_cxp_tiene_movimiento_contable,
    tipo_egreso_cxp_contabiliza,
    tipo_egreso_cxp_payload,
)


class ContabilizarEgresoCxpManualService:
    @classmethod
    def ejecutar(cls, user, egreso_id: int) -> dict[str, Any]:
        error_regla: Exception | None = None
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_CXP_MANUAL_EMPRESA",
            )
        envelope: EventEnvelope | None = None
        evento: EventoCola | None = None
        with transaction.atomic(using=db_alias):
            egreso = cls._bloquear(egreso_id)
            cls._validar_previo(user, egreso)
            if egreso.estado_interfaz_contabilidad == INTERFAZADO:
                raise ContabilizarDocumentoManualError(
                    "El documento ya está contabilizado.",
                    status_code=409,
                    code="CTB_CXP_MANUAL_YA",
                )
            existente = (
                DocumentoCt.objects.filter(
                    comp_egreso_origen_id=egreso.pk,
                    anulado=False,
                )
                .only("pk")
                .first()
            )
            if existente is not None:
                EgresoPago.objects.filter(pk=egreso.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.INTERFAZADO
                    ),
                )
                egreso.refresh_from_db()
                return cls._respuesta(egreso, existente.pk, idempotente=True)

            envelope, evento = cls._preparar_evento_manual(
                user,
                egreso,
                int(empresa_id),
            )
            cls._marcar_en_proceso(egreso)
            EventOutboxService.marcar_procesando(evento.pk)
            try:
                with transaction.atomic(using=db_alias):
                    resultado = ContabilizarDocumentoService._procesar_cxp(
                        envelope,
                        evento,
                    )
            except (
                ContabilizarDocumentoError,
                PeriodoClosedError,
                PeriodoNotFoundError,
                ContabilidadError,
            ) as exc:
                EgresoPago.objects.filter(pk=egreso.pk).update(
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
                egreso.refresh_from_db()
                return cls._respuesta(
                    egreso,
                    int(resultado.get("documento_ct_id") or 0),
                    idempotente=bool(resultado.get("idempotente")),
                    evento_cola_id=evento.pk,
                )

        if error_regla is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo contabilizar el documento CxP.",
            )
        code, mensaje = _mensaje_excepcion(error_regla)
        raise ContabilizarDocumentoManualError(
            mensaje,
            status_code=400,
            code=code,
        )

    @staticmethod
    def _bloquear(egreso_id: int) -> EgresoPago:
        egreso = (
            EgresoPago.objects.select_for_update(of=("self",))
            .select_related("bodega", "tercero")
            .filter(pk=egreso_id)
            .first()
        )
        if egreso is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el comprobante de egreso.",
                status_code=404,
                code="CTB_CXP_MANUAL_404",
            )
        return egreso

    @staticmethod
    def _validar_previo(user, egreso: EgresoPago) -> None:
        if not tipo_egreso_cxp_contabiliza(egreso.tipo_documento_egreso):
            raise ContabilizarDocumentoManualError(
                "Este tipo de documento CxP no tiene contabilización automática.",
                code="CTB_CXP_MANUAL_TIPO",
            )
        if egreso.anulado:
            raise ContabilizarDocumentoManualError(
                "El documento está anulado.",
                code="CTB_CXP_MANUAL_ANULADO",
            )
        if not egreso_cxp_tiene_movimiento_contable(egreso):
            raise ContabilizarDocumentoManualError(
                "El documento no tiene movimiento contabilizable.",
                code="CTB_CXP_MANUAL_DETALLE",
            )
        if not egreso_cxp_tiene_detalle_contabilizable(egreso):
            raise ContabilizarDocumentoManualError(
                "Este egreso solo incluye obligaciones de saldo inicial (importación). "
                "El asiento no se genera de forma automática: regístrelo en "
                "Contabilidad → Comprobantes.",
                code="CTB_CXP_MANUAL_SICXP",
            )
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_CXP_MANUAL_MODULO",
            )

    @staticmethod
    def _correlation_id_manual(egreso: EgresoPago) -> str:
        tipo_payload = tipo_egreso_cxp_payload(egreso.tipo_documento_egreso)
        return f"cxp-{tipo_payload}-{egreso.pk}-{MOMENTO_MANUAL}"

    @classmethod
    def _preparar_evento_manual(
        cls,
        user,
        egreso: EgresoPago,
        empresa_id: int,
    ) -> tuple[EventEnvelope, EventoCola]:
        tipo_payload = tipo_egreso_cxp_payload(egreso.tipo_documento_egreso)
        correlation_id = cls._correlation_id_manual(egreso)
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_CXP,
                "documento_id": egreso.pk,
                "tipo_documento_egreso": tipo_payload,
                "momento": MOMENTO_MANUAL,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        evento = EventOutboxService.registrar_local_publicado(
            stream_contabilidad(),
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_CXP,
            referencia_id=egreso.pk,
        )
        if evento.estado == EstadoEventoColaChoices.COMPLETADO:
            raise ContabilizarDocumentoManualError(
                "El documento ya está contabilizado.",
                status_code=409,
                code="CTB_CXP_MANUAL_YA",
            )
        return envelope, evento

    @staticmethod
    def _marcar_en_proceso(egreso: EgresoPago) -> None:
        EgresoPago.objects.filter(
            pk=egreso.pk,
            estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
        ).update(
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        )

    @staticmethod
    def _respuesta(
        egreso: EgresoPago,
        documento_ct_id: int,
        *,
        idempotente: bool,
        evento_cola_id: int | None = None,
    ) -> dict[str, Any]:
        return {
            "message": "Documento contabilizado.",
            "mensaje": "Documento contabilizado.",
            "data": {
                "egreso_id": egreso.pk,
                "documento_ct_id": documento_ct_id,
                "estado_interfaz_contabilidad": int(
                    egreso.estado_interfaz_contabilidad
                ),
                "idempotente": idempotente,
                "evento_cola_id": evento_cola_id,
            },
        }
