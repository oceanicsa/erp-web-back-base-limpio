"""Encola recibos POS para contabilización automática (HU-CTB-002 F6)."""

from __future__ import annotations

import logging
from typing import Any

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_POS,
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
from ewoa.pos.models.recibos_ingreso_egreso import EstadoInterfazContabilidadChoices
from ewoa.pos.utils.interfaz_contabilidad import (
    pos_recibo_contabiliza,
    tipo_recibo_pos_payload,
)

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_PUENTE_POS]"


class PosReciboInterfazContabilidadService:
    """Publica eventos de contabilización sin generar asientos en el request HTTP."""

    @classmethod
    def encolar_si_aplica(cls, user, recibo) -> dict[str, Any]:
        """
        Marca ``estado_interfaz_contabilidad=5`` y publica evento tras commit.

        ``documento_id`` en el payload es el PK del recibo POS (ingreso o egreso).
        """
        if not pos_recibo_contabiliza(recibo):
            if recibo.anulado:
                return {"aplica": False, "encolado": False, "motivo": "recibo_anulado"}
            if recibo.forma_de_pago_id is None:
                return {
                    "aplica": False,
                    "encolado": False,
                    "motivo": "sin_forma_pago",
                }
            return {"aplica": False, "encolado": False, "motivo": "sin_movimiento"}

        if recibo.estado_interfaz_contabilidad not in ESTADOS_REENCOLABLES_CONTABILIDAD:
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

        tipo_recibo = tipo_recibo_pos_payload(recibo)
        correlation_id = f"pos-{tipo_recibo}-{recibo.id}"
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_POS,
                "documento_id": recibo.id,
                "tipo_recibo_pos": tipo_recibo,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        model = type(recibo)

        def _marcar_en_proceso() -> bool:
            updated = model.objects.filter(
                pk=recibo.pk,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
            )
            if updated:
                recibo.estado_interfaz_contabilidad = (
                    EstadoInterfazContabilidadChoices.EN_PROCESO
                )
            return bool(updated)

        def _revertir_estado() -> None:
            model.objects.filter(pk=recibo.pk).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            )
            recibo.estado_interfaz_contabilidad = (
                EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
            )

        return encolar_contabilidad_on_commit_seguro(
            log_prefix=LOG_PREFIX,
            origen=ORIGEN_POS,
            referencia_id=recibo.id,
            correlation_id=correlation_id,
            envelope=envelope,
            marcar_en_proceso=_marcar_en_proceso,
            revertir_estado_interfaz=_revertir_estado,
            log_mensaje=(
                "%s encolado recibo_id=%s tipo=%s tenant=%s stream=%s evento_cola_id=%s"
            ),
            log_args=(LOG_PREFIX, recibo.id, tipo_recibo, empresa_id),
            respuesta_ok={"tipo_recibo_pos": tipo_recibo},
        )
