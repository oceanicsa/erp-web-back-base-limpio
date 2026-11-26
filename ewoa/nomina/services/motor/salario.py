"""Salario vigente de un contrato a una fecha."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ewoa.nomina.models import ContratoEmpleado, SueldoEmpleado


def salario_vigente(contrato: ContratoEmpleado, fecha_fin: date) -> Decimal:
    historial = (
        SueldoEmpleado.objects.filter(contrato=contrato, fecha__lte=fecha_fin)
        .order_by("-fecha", "-id")
        .first()
    )
    if historial is not None:
        return Decimal(historial.basico)
    return Decimal(contrato.salario_basico)


def salarios_vigentes(contratos, fecha_fin: date) -> dict[int, Decimal]:
    """El sueldo de cada contrato, con una sola lectura del historial."""
    por_contrato: dict[int, Decimal] = {}
    ids = [contrato.pk for contrato in contratos]
    if ids:
        historial = SueldoEmpleado.objects.filter(
            contrato_id__in=ids,
            fecha__lte=fecha_fin,
        ).order_by("-fecha", "-id")
        for fila in historial:
            por_contrato.setdefault(fila.contrato_id, Decimal(fila.basico))
    return {
        contrato.pk: por_contrato.get(
            contrato.pk, Decimal(contrato.salario_basico)
        )
        for contrato in contratos
    }
