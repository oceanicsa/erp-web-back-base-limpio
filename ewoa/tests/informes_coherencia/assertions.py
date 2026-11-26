"""Comparación de montos entre informes/PDF con alcance equivalente."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Union

Number = Union[Decimal, float, int, str, None]


def _a_decimal(valor: Number) -> Decimal:
    if valor is None:
        return Decimal("0")
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def assert_montos_equivalentes(
    esperado: Number,
    obtenido: Number,
    *,
    tol: Decimal = Decimal("0.01"),
    etiqueta: str = "",
) -> None:
    e = _a_decimal(esperado)
    o = _a_decimal(obtenido)
    diff = abs(e - o)
    if diff > tol:
        msg = f"Montos distintos: esperado={e} obtenido={o} diff={diff} tol={tol}"
        if etiqueta:
            msg = f"{etiqueta}: {msg}"
        raise AssertionError(msg)


def suma_campo(items: list[dict[str, Any]], campo: str) -> Decimal:
    return sum((_a_decimal(x.get(campo)) for x in items), Decimal("0"))
