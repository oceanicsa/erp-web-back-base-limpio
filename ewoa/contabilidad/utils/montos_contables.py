"""Utilidades de redondeo para asientos contables."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

MONEDA_DECIMALES = Decimal("0.01")


def normalizar_monto_contable(valor) -> Decimal:
    """Redondea a 2 decimales para evitar desbalances por ceros excesivos."""
    return Decimal(str(valor or 0)).quantize(MONEDA_DECIMALES, rounding=ROUND_HALF_UP)
