"""Encola recibos CxC para contabilización automática (HU-CTB-002 F4)."""

from __future__ import annotations

import logging
from typing import Any

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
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
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices, ReciboCaja
from ewoa.cxc.utils.interfaz_contabilidad import (
    MENSAJE_RECIBO_SALDO_INICIAL_CXC,
    recibo_cxc_tiene_detalle_contabilizable,
    recibo_cxc_tiene_movimiento_contable,
    tipo_recibo_cxc_contabiliza,
)

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_PUENTE_CXC]"


class ReciboInterfazContabilidadService:
    """Publica eventos de contabilización sin generar asientos en el request HTTP."""

    @classmethod
    def encolar_si_aplica(cls, user, recibo: ReciboCaja) -> dict[str, Any]:
        """
        Marca ``estado_interfaz_contabilidad=5`` y publica evento tras commit.

        ``documento_id`` en el payload es el PK de ``ReciboCaja``.
        """
        tipo_doc = recibo.tipo_documento_recibo
        if not tipo_recibo_cxc_contabiliza(tipo_doc):
            return {"aplica": False, "encolado": False, "motivo": "tipo_no_contabiliza"}

        if recibo.anulado:
            return {"aplica": False, "encolado": False, "motivo": "recibo_anulado"}
        if not recibo_cxc_tiene_movimiento_contable(recibo):
            return {"aplica": False, "encolado": False, "motivo": "sin_movimiento"}
        if not recibo_cxc_tiene_detalle_contabilizable(recibo):
            return {
                "aplica": True,
                "encolado": False,
                "motivo": "saldo_inicial_cxc",
                "mensaje": MENSAJE_RECIBO_SALDO_INICIAL_CXC,
            }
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

        correlation_id = f"cxc-{tipo_doc}-{recibo.id}"
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_CXC,
                "documento_id": recibo.id,
                "tipo_documento_recibo": tipo_doc,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )

        def _marcar_en_proceso() -> bool:
            updated = ReciboCaja.objects.filter(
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
            ReciboCaja.objects.filter(pk=recibo.pk).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            )
            recibo.estado_interfaz_contabilidad = (
                EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
            )

        return encolar_contabilidad_on_commit_seguro(
            log_prefix=LOG_PREFIX,
            origen=ORIGEN_CXC,
            referencia_id=recibo.id,
            correlation_id=correlation_id,
            envelope=envelope,
            marcar_en_proceso=_marcar_en_proceso,
            revertir_estado_interfaz=_revertir_estado,
            log_mensaje=(
                "%s encolado recibo_id=%s tipo=%s tenant=%s stream=%s evento_cola_id=%s"
            ),
            log_args=(LOG_PREFIX, recibo.id, tipo_doc, empresa_id),
            respuesta_ok={"tipo_documento_recibo": tipo_doc},
        )
