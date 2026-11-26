"""Tramos de incapacidad común: 66,67 % hasta el día 90 y 50 % después."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from ewoa.nomina.models import NominaNovedadPila

PCT_INCAPACIDAD_COMUN = Decimal("66.67") / Decimal("100")
PCT_INCAPACIDAD_50 = Decimal("50") / Decimal("100")
DIA_TRAMO_50 = 90
DIA_FUERA_DEL_BANCO = 180


def dias_calendario(inicio: date, fin: date) -> int:
    if fin < inicio:
        return 0
    return (fin - inicio).days + 1


def dias_previos_incapacidad(fila: NominaNovedadPila, hasta: date) -> int:
    """Días de la cadena anteriores a ``hasta``. Una incapacidad nueva empieza en 1."""
    if not fila.prorroga_de_id:
        return 0
    raiz_id = fila.prorroga_de_id
    filas = NominaNovedadPila.objects.filter(pk=raiz_id) | (
        NominaNovedadPila.objects.filter(prorroga_de_id=raiz_id)
    )
    total = 0
    for row in filas.order_by("fecha_inicio", "id"):
        if row.fecha_fin < hasta:
            total += dias_calendario(row.fecha_inicio, row.fecha_fin)
            continue
        if row.fecha_inicio < hasta:
            corte = min(row.fecha_fin, hasta - timedelta(days=1))
            total += dias_calendario(row.fecha_inicio, corte)
    return total


def tramos_incapacidad(previos: int, cantidad: int) -> list[tuple[int, Decimal, bool]]:
    """Días del período partidos en (cantidad, porcentaje, fuera del banco)."""
    grupos: list[tuple[int, Decimal, bool]] = []
    actual: tuple[Decimal, bool] | None = None
    dias = 0
    for offset in range(cantidad):
        numero = previos + offset + 1
        if numero <= DIA_TRAMO_50:
            clave = (PCT_INCAPACIDAD_COMUN, False)
        elif numero <= DIA_FUERA_DEL_BANCO:
            clave = (PCT_INCAPACIDAD_50, False)
        else:
            clave = (PCT_INCAPACIDAD_50, True)
        if actual == clave:
            dias += 1
            continue
        if actual is not None:
            grupos.append((dias, actual[0], actual[1]))
        actual = clave
        dias = 1
    if actual is not None:
        grupos.append((dias, actual[0], actual[1]))
    return grupos
