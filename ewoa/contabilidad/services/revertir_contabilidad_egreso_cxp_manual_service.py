"""
Reversión síncrona de contabilidad de egresos / notas crédito CxP.
"""

# pylint: disable=protected-access,duplicate-code

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import INTERFAZADO
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_CXP,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    _mensaje_excepcion,
)
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.core.queue import EventEnvelope
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.cxp.models.egreso_pago import EgresoPago, EstadoInterfazContabilidadChoices
from ewoa.cxp.utils.interfaz_contabilidad import (
    egreso_cxp_tiene_asiento_ct_vigente,
    tipo_egreso_cxp_contabiliza,
)


class RevertirContabilidadEgresoCxpManualService:
    @classmethod
    def ejecutar(cls, user, egreso_id: int) -> dict[str, Any]:
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_CXP_REV_EMPRESA",
            )

        with transaction.atomic(using=db_alias):
            egreso = cls._bloquear(egreso_id)
            cls._validar_previo(user, egreso)
            documento_ct = ReversionInterfazContabilidadService._buscar_documento_ct(
                ORIGEN_CXP,
                egreso.pk,
                None,
            )
            if documento_ct is None:
                raise ContabilizarDocumentoManualError(
                    "No hay comprobante contable asociado a este documento.",
                    code="CTB_CXP_REV_SIN_CT",
                )
            if documento_ct.anulado:
                EgresoPago.objects.filter(pk=egreso.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
                    ),
                )
                egreso.refresh_from_db()
                return cls._respuesta(egreso, documento_ct.pk, idempotente=True)

            envelope = EventEnvelope.create(
                EVENT_REVERTIR_CONTABILIDAD,
                tenant_id=int(empresa_id),
                payload={
                    "origen": ORIGEN_CXP,
                    "documento_id": egreso.pk,
                },
                correlation_id=f"rev-manual-cxp-{egreso.pk}",
            )
            try:
                resultado = RevertirContabilidadService._procesar(envelope)
            except (
                ContabilizarDocumentoReglaError,
                ContabilizarDocumentoError,
                PeriodoClosedError,
                PeriodoNotFoundError,
                ContabilidadError,
            ) as exc:
                code, mensaje = _mensaje_excepcion(exc)
                if isinstance(exc, PeriodoClosedError):
                    mensaje = (
                        "El período contable del comprobante está cerrado. "
                        "No se puede revertir la contabilización."
                    )
                    code = "CTB_CXP_REV_PERIODO_CERRADO"
                raise ContabilizarDocumentoManualError(
                    mensaje,
                    status_code=400,
                    code=code,
                ) from exc

            if not resultado.get("procesado"):
                motivo = resultado.get("motivo") or "sin_documento_ct"
                raise ContabilizarDocumentoManualError(
                    "No se pudo revertir la contabilización del documento.",
                    code=f"CTB_CXP_REV_{motivo}",
                )

            egreso.refresh_from_db()
            return cls._respuesta(
                egreso,
                int(resultado.get("documento_ct_id") or documento_ct.pk),
                idempotente=bool(resultado.get("idempotente")),
            )

    @staticmethod
    def _bloquear(egreso_id: int) -> EgresoPago:
        egreso = (
            EgresoPago.objects.select_for_update(of=("self",))
            .filter(pk=egreso_id)
            .first()
        )
        if egreso is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el comprobante de egreso.",
                status_code=404,
                code="CTB_CXP_REV_404",
            )
        return egreso

    @staticmethod
    def _validar_previo(user, egreso: EgresoPago) -> None:
        if not tipo_egreso_cxp_contabiliza(egreso.tipo_documento_egreso):
            raise ContabilizarDocumentoManualError(
                "Este tipo de documento CxP no tiene contabilización.",
                code="CTB_CXP_REV_TIPO",
            )
        if egreso.anulado:
            raise ContabilizarDocumentoManualError(
                "El documento está anulado.",
                code="CTB_CXP_REV_ANULADO",
            )
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_CXP_REV_MODULO",
            )
        marcado_interfazado = int(egreso.estado_interfaz_contabilidad) == INTERFAZADO
        if not egreso_cxp_tiene_asiento_ct_vigente(egreso) and not marcado_interfazado:
            raise ContabilizarDocumentoManualError(
                "Solo puede revertir contabilidad cuando el documento está "
                "contabilizado.",
                code="CTB_CXP_REV_ESTADO",
            )

    @staticmethod
    def _respuesta(
        egreso: EgresoPago,
        documento_ct_id: int,
        *,
        idempotente: bool,
    ) -> dict[str, Any]:
        return {
            "message": "Contabilización revertida. Puede volver a contabilizar.",
            "mensaje": "Contabilización revertida. Puede volver a contabilizar.",
            "data": {
                "egreso_id": egreso.pk,
                "documento_ct_id": documento_ct_id,
                "estado_interfaz_contabilidad": int(
                    egreso.estado_interfaz_contabilidad
                ),
                "idempotente": idempotente,
            },
        }
