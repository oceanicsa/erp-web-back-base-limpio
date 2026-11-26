"""Validación de entrada para API extracto bancario CxC."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, TypedDict

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError


class DetallePagoExtracto(TypedDict):
    valor_pagado: Decimal
    valor_retefuente: Decimal
    valor_reteica: Decimal


def parse_movimiento_ids(raw: Any) -> List[int]:
    if not isinstance(raw, list):
        raise CxcCatalogoError(
            code="CXC_EXT_023",
            message="movimiento_ids debe ser una lista de enteros.",
            solution="Envíe movimiento_ids como array JSON, por ejemplo [1, 2, 3].",
            field="movimiento_ids",
        )
    ids: List[int] = []
    for item in raw:
        try:
            ids.append(int(item))
        except (TypeError, ValueError) as exc:
            raise CxcCatalogoError(
                code="CXC_EXT_024",
                message="Cada movimiento_id debe ser un número entero.",
                solution="Revise los identificadores enviados.",
                field="movimiento_ids",
            ) from exc
    return ids


def parse_selecciones(raw: Any) -> Dict[str, int]:
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise CxcCatalogoError(
            code="CXC_EXT_025",
            message="selecciones debe ser un objeto.",
            solution='Envíe selecciones como {"movimiento_id": documento_cxc_id}.',
            field="selecciones",
        )
    out: Dict[str, int] = {}
    for key, value in raw.items():
        try:
            out[str(key)] = int(value)
        except (TypeError, ValueError) as exc:
            raise CxcCatalogoError(
                code="CXC_EXT_026",
                message="Cada selección debe ser un documento_cxc_id entero.",
                solution="Revise el objeto selecciones.",
                field="selecciones",
            ) from exc
    return out


def _parse_decimal_no_neg(raw: Any, *, field: str) -> Decimal:
    if raw in (None, ""):
        return Decimal("0")
    try:
        val = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CxcCatalogoError(
            code="CXC_EXT_038",
            message=f"El campo {field} debe ser un número válido.",
            solution=f"Revise {field} en detalles_pago.",
            field=field,
        ) from exc
    if val < 0:
        raise CxcCatalogoError(
            code="CXC_EXT_039",
            message=f"El campo {field} no puede ser negativo.",
            solution=f"Revise {field} en detalles_pago.",
            field=field,
        )
    return val


def parse_detalles_pago(raw: Any) -> Dict[str, DetallePagoExtracto]:
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise CxcCatalogoError(
            code="CXC_EXT_040",
            message="detalles_pago debe ser un objeto.",
            solution='Envíe detalles_pago como {"movimiento_id": {...}}.',
            field="detalles_pago",
        )
    out: Dict[str, DetallePagoExtracto] = {}
    for key, row in raw.items():
        if not isinstance(row, dict):
            raise CxcCatalogoError(
                code="CXC_EXT_041",
                message="Cada detalle de pago debe ser un objeto.",
                solution="Revise detalles_pago.",
                field="detalles_pago",
            )
        rete_fuente = _parse_decimal_no_neg(
            row.get("valor_retefuente"), field="valor_retefuente"
        )
        rete_ica = _parse_decimal_no_neg(row.get("valor_reteica"), field="valor_reteica")
        valor_pagado = _parse_decimal_no_neg(row.get("valor_pagado"), field="valor_pagado")
        if valor_pagado <= 0:
            raise CxcCatalogoError(
                code="CXC_EXT_042",
                message="valor_pagado debe ser mayor que cero.",
                solution="Indique el valor pagado en la factura.",
                field="valor_pagado",
            )
        if rete_fuente + rete_ica >= valor_pagado:
            raise CxcCatalogoError(
                code="CXC_EXT_043",
                message="La suma de retenciones debe ser menor que valor_pagado.",
                solution="Ajuste retenciones o valor pagado.",
                field="detalles_pago",
            )
        out[str(key)] = {
            "valor_pagado": valor_pagado,
            "valor_retefuente": rete_fuente,
            "valor_reteica": rete_ica,
        }
    return out


def parse_documento_cxc_id(raw: Any) -> int:
    if raw in (None, ""):
        raise CxcCatalogoError(
            code="CXC_EXT_031",
            message="documento_cxc_id es requerido.",
            solution="Seleccione una factura con saldo.",
            field="documento_cxc_id",
        )
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise CxcCatalogoError(
            code="CXC_EXT_032",
            message="documento_cxc_id debe ser un número entero.",
            solution="Revise el identificador de la factura.",
            field="documento_cxc_id",
        ) from exc
