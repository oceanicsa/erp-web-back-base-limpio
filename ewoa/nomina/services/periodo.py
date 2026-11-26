"""Deriva fechas de un movimiento de nómina a partir de mes/año/quincena."""

from __future__ import annotations
from django.utils.translation import gettext as _

from calendar import monthrange
from datetime import date

from ewoa.nomina.errors.errores_nomina import NominaPeriodoError

NOMBRES_MES = (
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def nombre_default(mes: int, anio: int) -> str:
    if mes < 1 or mes > 12:
        raise NominaPeriodoError("mes debe estar entre 1 y 12")
    return f"Nómina {NOMBRES_MES[mes]} {anio}"


def resolver_periodo(
    numero_periodos_mes: int,
    anio: int,
    mes: int,
    quincena: int | None,
) -> tuple[date, date]:
    if mes < 1 or mes > 12:
        raise NominaPeriodoError("mes debe estar entre 1 y 12")
    ultimo = monthrange(anio, mes)[1]
    if numero_periodos_mes == 1:
        if quincena is not None:
            raise NominaPeriodoError(
                _("No envíe quincena para un tipo de nómina mensual")
            )
        return date(anio, mes, 1), date(anio, mes, ultimo)
    if numero_periodos_mes == 2:
        if quincena not in (1, 2):
            raise NominaPeriodoError(
                "Indique quincena 1 o 2 para un tipo de nómina quincenal"
            )
        if quincena == 1:
            return date(anio, mes, 1), date(anio, mes, 15)
        return date(anio, mes, 16), date(anio, mes, ultimo)
    raise NominaPeriodoError(
        "Solo se liquida mensual (1 período) o quincenal (2 períodos) en v1"
    )
