"""Encola documentos de inventario para contabilización automática (HU-CTB-002 F2)."""

from __future__ import annotations

import logging
from typing import Any, Literal

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    MOMENTO_CERRAR,
    MOMENTO_PAGAR,
    ORIGEN_INVENTORY,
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
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_contabiliza_al_cerrar,
    documento_contabiliza_al_pagar,
    documento_requiere_interfaz_contabilidad,
    documento_tiene_detalle_contabilizable,
)

logger = logging.getLogger(__name__)

LOG_PREFIX = "[CTB_PUENTE]"
MomentoContabilidad = Literal["cerrar", "pagar"]


class DocumentoInterfazContabilidadService:
    """Publica eventos de contabilización sin generar asientos en el request HTTP."""

    @classmethod
    def encolar_si_aplica(
        cls,
        user,
        documento: Documento,
        *,
        momento: MomentoContabilidad,
    ) -> dict[str, Any]:
        """
        Marca ``estado_interfaz_contabilidad=5`` y publica evento tras commit.

        Si el encolado falla, no propaga la excepción: revierte el estado del
        documento y persiste el error en ``EventoCola`` para reintento manual.

        Returns:
            Dict con ``aplica``, ``encolado`` y motivo cuando no aplica.
        """
        if momento not in (MOMENTO_CERRAR, MOMENTO_PAGAR):
            return {"aplica": False, "encolado": False, "motivo": "momento_invalido"}

        if not documento_requiere_interfaz_contabilidad(documento):
            return {"aplica": False, "encolado": False, "motivo": "modo_no_interfaz"}
        if momento == MOMENTO_CERRAR and not documento_contabiliza_al_cerrar(
            documento
        ):
            return {"aplica": False, "encolado": False, "motivo": "modo_no_cerrar"}
        if momento == MOMENTO_PAGAR and not documento_contabiliza_al_pagar(documento):
            return {"aplica": False, "encolado": False, "motivo": "modo_no_pagar"}

        if documento.anulado:
            return {"aplica": False, "encolado": False, "motivo": "documento_anulado"}
        # Productos, AF (HU-AF-05) o gastos (HU-04); no exigir solo inm_documento_item.
        if not documento_tiene_detalle_contabilizable(documento):
            return {"aplica": False, "encolado": False, "motivo": "sin_items"}
        if (
            documento.estado_interfaz_contabilidad
            not in ESTADOS_REENCOLABLES_CONTABILIDAD
        ):
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "estado_interfaz_no_pendiente",
            }
        if momento == MOMENTO_PAGAR and not documento.es_pagado():
            return {"aplica": False, "encolado": False, "motivo": "documento_no_pagado"}

        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            return {"aplica": False, "encolado": False, "motivo": "sin_empresa"}
        if not empresa_tiene_modulo_contabilidad(empresa_id):
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "sin_modulo_contabilidad",
            }

        correlation_id = f"inv-doc-{documento.id}-{momento}"
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": documento.id,
                "momento": momento,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )

        def _marcar_en_proceso() -> bool:
            updated = Documento.objects.filter(
                pk=documento.pk,
                estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
            ).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
            )
            if updated:
                documento.estado_interfaz_contabilidad = (
                    EstadoInterfazContabilidadChoices.EN_PROCESO
                )
            return bool(updated)

        def _revertir_estado() -> None:
            Documento.objects.filter(pk=documento.pk).update(
                estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            )
            documento.estado_interfaz_contabilidad = (
                EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
            )

        return encolar_contabilidad_on_commit_seguro(
            log_prefix=LOG_PREFIX,
            origen=ORIGEN_INVENTORY,
            referencia_id=documento.id,
            correlation_id=correlation_id,
            envelope=envelope,
            marcar_en_proceso=_marcar_en_proceso,
            revertir_estado_interfaz=_revertir_estado,
            log_mensaje=(
                "%s encolado doc_id=%s momento=%s tenant=%s stream=%s evento_cola_id=%s"
            ),
            log_args=(LOG_PREFIX, documento.id, momento, empresa_id),
            respuesta_ok={"momento": momento},
        )
