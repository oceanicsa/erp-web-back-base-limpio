"""Cálculo de montos por horas extra / recargo (HE)."""

from __future__ import annotations

from decimal import Decimal

from ewoa.nomina.services.motor.constantes import DIAS_BASE_MENSUAL


def calcular_monto_he(
    salario: Decimal,
    jornada_semanal_horas: Decimal,
    recargo_pct: Decimal | None,
    cantidad: Decimal,
) -> Decimal:
    horas_mes = (jornada_semanal_horas / Decimal("6")) * DIAS_BASE_MENSUAL
    if horas_mes == 0:
        return Decimal("0")
    valor_hora = salario / horas_mes
    recargo = recargo_pct or Decimal("0")
    factor = Decimal("1") + (recargo / Decimal("100"))
    return valor_hora * factor * cantidad
