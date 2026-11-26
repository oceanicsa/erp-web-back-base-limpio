"""Redondeo PILA según Decreto 1990 de 2016 (clsPilaRedondeo)."""

from __future__ import annotations
from django.utils.translation import gettext as _

from decimal import ROUND_DOWN, Decimal

CERO = Decimal("0")
CIEN = Decimal("100")
DOS_DECIMALES = Decimal("0.01")
DIAS_MES = Decimal("30")


def _al_peso_superior(valor: Decimal) -> Decimal:
    entero = valor.to_integral_value(rounding=ROUND_DOWN)
    if valor > entero:
        return entero + 1
    return entero


def _al_multiplo_superior(valor: Decimal, multiplo: Decimal) -> Decimal:
    resto = valor % multiplo
    if resto == 0:
        return valor
    return valor + (multiplo - resto)


def redondear_ibc(
    valor: Decimal,
    dias: int,
    salario_minimo: Decimal,
    *,
    permitir_inferior: bool = False,
) -> Decimal:
    """IBC al peso superior, con piso del SMMLV prorrateado a los días."""
    resultado = _al_peso_superior(Decimal(valor))
    if permitir_inferior or not (1 <= dias <= 30):
        return resultado
    if salario_minimo <= 0:
        raise ValueError(_("No ha establecido el salario mínimo."))
    proporcion = (Decimal(salario_minimo) / DIAS_MES) * Decimal(dias)
    piso = redondear_ibc(proporcion, 0, salario_minimo, permitir_inferior=True)
    if resultado < piso:
        return piso
    return resultado


def redondear_aporte(valor: Decimal) -> Decimal:
    """Cotización al múltiplo de 100 superior, tras truncar a dos decimales."""
    monto = Decimal(valor)
    if monto % CIEN == 0 and monto == monto.to_integral_value():
        return monto
    truncado = monto.quantize(DOS_DECIMALES, rounding=ROUND_DOWN)
    al_peso = _al_peso_superior(truncado)
    if al_peso % CIEN != 0:
        al_peso = _al_multiplo_superior(al_peso, CIEN)
    return al_peso


def calcular_aporte(
    ibc: Decimal,
    tarifa: Decimal,
    dias: int,
    salario_minimo: Decimal,
    *,
    permitir_inferior: bool = False,
) -> Decimal:
    """tarifa en decimal (0.16 = 16 %). Siempre Decreto 1990."""
    bruto = Decimal(ibc) * Decimal(tarifa)
    aporte = redondear_aporte(bruto)
    if permitir_inferior or not (1 <= dias <= 30):
        return aporte
    ibc_min = redondear_ibc(salario_minimo, dias, salario_minimo)
    piso = calcular_aporte(
        ibc_min,
        tarifa,
        0,
        salario_minimo,
        permitir_inferior=True,
    )
    if aporte < piso:
        return piso
    return aporte
