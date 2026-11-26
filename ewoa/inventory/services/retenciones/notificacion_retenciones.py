# -*- coding: utf-8 -*-
"""Mensajes de retención automática para API / front (RF e ICA por separado)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.retenciones.constants import (
    FAMILIA_RETEICA,
    FAMILIA_RETEFUENTE,
    PREFIJO_REGLA_RETEICA,
    PREFIJO_REGLA_RETEFUENTE,
)
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)


def _q6(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.000001"))


def _familia_desde_regla(codigo: str) -> str | None:
    if codigo.startswith(PREFIJO_REGLA_RETEFUENTE):
        return FAMILIA_RETEFUENTE
    if codigo.startswith(PREFIJO_REGLA_RETEICA):
        return FAMILIA_RETEICA
    return None


def _motivo_familia(logs: List[dict], familia: str) -> str:
    pref = (
        PREFIJO_REGLA_RETEFUENTE
        if familia == FAMILIA_RETEFUENTE
        else PREFIJO_REGLA_RETEICA
    )
    for row in reversed(logs):
        codigo = str(row.get("regla_ejecutada") or "")
        if not codigo.startswith(pref):
            continue
        if row.get("aplico"):
            return str(row.get("motivo") or codigo)
        motivo = str(row.get("motivo") or "").strip()
        if motivo:
            return motivo
    for row in logs:
        codigo = str(row.get("regla_ejecutada") or "")
        if codigo.startswith("orquestador."):
            return str(row.get("motivo") or "")
    return "No aplica retención automática para este documento."


def _bloque_familia(
    *,
    familia: str,
    etiqueta: str,
    valor: Decimal,
    logs: List[dict],
    manual: bool,
) -> Dict[str, Any]:
    aplico = valor > 0
    regla = None
    if aplico:
        pref = (
            PREFIJO_REGLA_RETEFUENTE
            if familia == FAMILIA_RETEFUENTE
            else PREFIJO_REGLA_RETEICA
        )
        for row in logs:
            if row.get("aplico") and str(row.get("regla_ejecutada") or "").startswith(
                pref
            ):
                regla = row.get("regla_ejecutada")
                break
        if manual and regla is None:
            regla = "retencion.manual"
        mensaje = f"{etiqueta} aplicada: {_q6(valor)}"
    else:
        mensaje = _motivo_familia(logs, familia)
        if manual:
            mensaje = f"{etiqueta} en 0 (captura manual activa; no se recalcula)."

    return {
        "aplico": aplico,
        "valor": str(_q6(valor)),
        "mensaje": mensaje,
        "regla": regla,
    }


def construir_payload_retenciones_documento(
    documento_id: int,
    *,
    simulacion: bool = False,
) -> Dict[str, Any]:
    """
    Resumen RF / ICA independiente para tooltip, toast o respuesta de pagar.
    """
    documento = Documento.objects.filter(id=documento_id).first()
    if documento is None:
        return {}

    manual = bool(documento.retencion_manual)
    rf = Decimal(str(documento.tot_valor_retefuente or 0))
    ri = Decimal(str(documento.tot_valor_reteica or 0))

    logs: List[dict] = []
    if not simulacion:
        logs = RetencionesAutomaticasService.resumen_ultima_ejecucion(documento_id)

    return {
        "simulacion": simulacion,
        "retencion_manual": manual,
        "tot_valor_retefuente": str(_q6(rf)),
        "tot_valor_reteica": str(_q6(ri)),
        "retefuente": _bloque_familia(
            familia=FAMILIA_RETEFUENTE,
            etiqueta="Retención en la fuente",
            valor=rf,
            logs=logs,
            manual=manual,
        ),
        "reteica": _bloque_familia(
            familia=FAMILIA_RETEICA,
            etiqueta="Retención ICA",
            valor=ri,
            logs=logs,
            manual=manual,
        ),
    }


def simular_retenciones_automaticas(documento_id: int) -> Optional[Dict[str, Any]]:
    """
    Ejecuta el orquestador en transacción con rollback (no persiste).
    """
    from django.db import transaction

    from ewoa.inventory.services.retenciones.resolver_contexto import (
        documento_aplica_orquestador,
    )

    try:
        documento = Documento.objects.select_related("tipo_de_documento").get(
            id=documento_id
        )
    except Documento.DoesNotExist:
        return None

    if not documento_aplica_orquestador(documento):
        return None

    if documento.retencion_manual:
        payload = construir_payload_retenciones_documento(documento_id)
        payload["simulacion"] = True
        return payload

    with transaction.atomic():
        ejec = RetencionesAutomaticasService.ejecutar(documento, forzar=False)
        if ejec is None:
            transaction.set_rollback(True)
            return None
        logs = RetencionesAutomaticasService.resumen_ultima_ejecucion(documento_id)
        rf = Decimal(str(ejec.tot_valor_retefuente or 0))
        ri = Decimal(str(ejec.tot_valor_reteica or 0))
        payload = {
            "simulacion": True,
            "retencion_manual": False,
            "tot_valor_retefuente": str(_q6(rf)),
            "tot_valor_reteica": str(_q6(ri)),
            "retefuente": _bloque_familia(
                familia=FAMILIA_RETEFUENTE,
                etiqueta="Retención en la fuente (estimada)",
                valor=rf,
                logs=logs,
                manual=False,
            ),
            "reteica": _bloque_familia(
                familia=FAMILIA_RETEICA,
                etiqueta="Retención ICA (estimada)",
                valor=ri,
                logs=logs,
                manual=False,
            ),
            "logs": logs,
        }
        transaction.set_rollback(True)
    return payload
