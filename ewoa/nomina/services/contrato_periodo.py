"""Contrato vigente de cada empleado en un período, en una sola consulta."""

from __future__ import annotations

from datetime import date

from django.db.models import Q

from ewoa.nomina.models import ContratoEmpleado


def contratos_del_periodo(
    empleado_ids,
    inicio: date,
    fin: date,
    *relaciones: str,
) -> dict:
    if not empleado_ids:
        return {}
    consulta = (
        ContratoEmpleado.objects.filter(
            empleado_id__in=list(empleado_ids),
            fecha_ingreso__lte=fin,
        )
        .filter(Q(fecha_retiro__isnull=True) | Q(fecha_retiro__gte=inicio))
        .order_by("-fecha_ingreso", "-id")
    )
    if relaciones:
        consulta = consulta.select_related(*relaciones)
    por_empleado = {}
    for contrato in consulta:
        por_empleado.setdefault(contrato.empleado_id, contrato)
    return por_empleado
