"""
Utilidades formato nómina electrónica.
"""

from decimal import ROUND_HALF_UP, Decimal


def formatear_numero_2dec(valor) -> str:
    dec = Decimal(str(valor or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(dec, "f")
