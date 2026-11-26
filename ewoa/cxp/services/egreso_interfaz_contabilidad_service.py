"""Encola egresos CxP para contabilización automática (HU-CTB-002 F5)."""

from __future__ import annotations

import logging
from typing import Any

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXP,
    payload_usuario_disparador,
)
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.interfaz_contabilidad_outbox import (
    encolar_contabilidad_on_commit_seguro,
)
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad,
)
from ewoa.cxp.models.egreso_pago import EgresoPago, EstadoInterfazContabilidadChoices
from ewoa.cxp.utils.interfaz_contabilidad import (
    MENSAJE_EGRESO_SALDO_INICIAL_CXP,
    egreso_cxp_tiene_detalle_contabilizable,
    egreso_cxp_tiene_movimiento_contable,
    tipo_egreso_cxp_contabiliza,
    tipo_egreso_cxp_payload,
)

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_PUENTE_CXP]"


class EgresoInterfazContabilidadService:
    """Publica eventos de contabilización sin generar asientos en el request HTTP."""

    @classmethod
    def encolar_si_aplica(cls, user, egreso: EgresoPago) -> dict[str, Any]:
        """
        Marca ``estado_interfaz_contabilidad=5`` y publica evento tras commit.

        ``documento_id`` en el payload es el PK de ``EgresoPago``.
        """
        tipo_doc = egreso.tipo_documento_egreso
        if not tipo_egreso_cxp_contabiliza(tipo_doc):
            return {"aplica": False, "encolado": False, "motivo": "tipo_no_contabiliza"}

        if egreso.anulado:
            return {"aplica": False, "encolado": False, "motivo": "egreso_anulado"}
        if not egreso_cxp_tiene_movimiento_contable(egreso):
            return {"aplica": False, "encolado": False, "motivo": "sin_movimiento"}
        if not egreso_cxp_tiene_detalle_contabilizable(egreso):
            return {
                "aplica": True,
                "encolado": False,
                "motivo": "saldo_inicial_cxp",
                "mensaje": MENSAJE_EGRESO_SALDO_INICIAL_CXP,
            }
        if egreso.estado_interfaz_contabilidad not in ESTADOS_REENCOLABLES_CONTABILIDAD:
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "estado_interfaz_no_pendiente",
            }

        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            return {"aplica": False, "encolado": False, "motivo": "sin_empresa"}
        if not empresa_tiene_modulo_contabilidad(empresa_id):
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "sin_modulo_contabilidad",
            }

        tipo_payload = tipo_egreso_cxp_payload(tipo_doc)
        correlation_id = f"cxp-{tipo_payload}-{egreso.id}"
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_CXP,
                "documento_id": egreso.id,
                "tipo_documento_egreso": tipo_payload,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )

        def _marcar_en_proceso() -> bool:
            updated = EgresoPago.objects.filter(
                pk=egreso.pk,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
            )
            if updated:
                egreso.estado_interfaz_contabilidad = (
                    EstadoInterfazContabilidadChoices.EN_PROCESO
                )
            return bool(updated)

        def _revertir_estado() -> None:
            EgresoPago.objects.filter(pk=egreso.pk).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            )
            egreso.estado_interfaz_contabilidad = (
                EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
            )

        return encolar_contabilidad_on_commit_seguro(
            log_prefix=LOG_PREFIX,
            origen=ORIGEN_CXP,
            referencia_id=egreso.id,
            correlation_id=correlation_id,
            envelope=envelope,
            marcar_en_proceso=_marcar_en_proceso,
            revertir_estado_interfaz=_revertir_estado,
            log_mensaje=(
                "%s encolado egreso_id=%s tipo=%s tenant=%s stream=%s evento_cola_id=%s"
            ),
            log_args=(LOG_PREFIX, egreso.id, tipo_payload, empresa_id),
            respuesta_ok={"tipo_documento_egreso": tipo_payload},
        )
