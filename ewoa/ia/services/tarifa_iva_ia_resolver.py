"""Resuelve tarifa_iva (ID) en payloads de creación vía OceanicIA."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva

_PCT_EN_TEXTO = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def _mensaje_tarifa_iva_no_resuelta() -> str:
    return (
        "Indícame el porcentaje de IVA del producto "
        "(por ejemplo 5 % o 19 %) y lo busco en el catálogo."
    )


def _tarifa_por_porcentaje(pct: Decimal) -> DianTarifaIva | None:
    return (
        DianTarifaIva.objects.filter(porcentaje=pct, activo=True)
        .order_by("id")
        .first()
    )


def _parsear_porcentaje(valor: Any) -> Decimal | None:
    texto = str(valor).strip()
    if not texto:
        return None
    match = _PCT_EN_TEXTO.search(texto)
    if match:
        texto = match.group(1).replace(",", ".")
    else:
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None


def normalizar_tarifa_iva_en_payload(raw: dict[str, Any]) -> None:
    """
    Convierte tarifa_iva a ID numérico (PK DianTarifaIva) in-place.

    Acepta ID, porcentaje numérico o etiqueta tipo «5.00 % (IVA 5%)».
    """
    valor = raw.get("tarifa_iva")
    if valor in (None, ""):
        return

    tid: int | None = None
    try:
        tid = int(valor)
    except (TypeError, ValueError):
        tid = None

    if tid is not None:
        if DianTarifaIva.objects.filter(pk=tid, activo=True).exists():
            raw["tarifa_iva"] = tid
            return
        tarifa = _tarifa_por_porcentaje(Decimal(str(tid)))
        if tarifa is not None:
            raw["tarifa_iva"] = tarifa.id
            return

    pct = _parsear_porcentaje(valor)
    if pct is not None:
        tarifa = _tarifa_por_porcentaje(pct)
        if tarifa is not None:
            raw["tarifa_iva"] = tarifa.id
            return

    raise IaAccionNoEjecutableError(motivo=_mensaje_tarifa_iva_no_resuelta())
