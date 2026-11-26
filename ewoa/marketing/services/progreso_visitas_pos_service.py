"""Progreso de programas de visitas para el POS (touchscreen)."""

from __future__ import annotations

from typing import TypedDict

from ewoa.marketing.models.base import EstadoProgresoCuponChoices
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.progreso_cupon import ProgresoCuponVisita
from ewoa.marketing.services.cupon_disponibilidad_pos_service import (
    resolver_cupon_disponibilidad_pos,
)


class ProgresoVisitasPosItem(TypedDict):
    programa_id: int
    programa_nombre: str
    visitas_acumuladas: int
    visitas_requeridas: int


class ProgresoVisitasPosResponse(TypedDict):
    tercero: int
    programas: list[ProgresoVisitasPosItem]


def resolver_progreso_visitas_pos(
    empresa_id: int, tercero_id: int
) -> ProgresoVisitasPosResponse:
    """
    Programas activos con más de una visita requerida y progreso del cliente en curso.
    """
    vacio: ProgresoVisitasPosResponse = {"tercero": tercero_id, "programas": []}
    disponibilidad = resolver_cupon_disponibilidad_pos(empresa_id)
    if not disponibilidad.get("habilitado"):
        return vacio

    programas = ProgramaCuponVisita.objects.filter(
        activo=True, visitas_requeridas__gt=1
    ).order_by("nombre")
    if not programas.exists():
        return vacio

    progresos = {
        p.programa_id: p
        for p in ProgresoCuponVisita.objects.filter(
            tercero_id=tercero_id, programa_id__in=programas.values_list("pk", flat=True)
        )
    }

    items: list[ProgresoVisitasPosItem] = []
    for programa in programas:
        progreso = progresos.get(programa.pk)
        if not progreso:
            continue
        if progreso.estado == EstadoProgresoCuponChoices.COMPLETADO:
            if progreso.visitas_acumuladas >= programa.visitas_requeridas:
                continue
        acumuladas = progreso.visitas_acumuladas
        if acumuladas >= programa.visitas_requeridas:
            continue
        items.append(
            {
                "programa_id": programa.pk,
                "programa_nombre": programa.nombre,
                "visitas_acumuladas": acumuladas,
                "visitas_requeridas": programa.visitas_requeridas,
            }
        )

    return {"tercero": tercero_id, "programas": items}
