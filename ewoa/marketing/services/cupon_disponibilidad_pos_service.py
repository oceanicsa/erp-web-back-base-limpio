"""Disponibilidad de cupones de marketing para el POS (touchscreen)."""

from __future__ import annotations

from typing import TypedDict

from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.services.marketing_cupo_service import obtener_cupo_marketing


class CuponDisponibilidadPos(TypedDict):
    habilitado: bool
    marketing_activo: bool
    programas_activos: bool
    campanas_activas: bool


def resolver_cupon_disponibilidad_pos(empresa_id: int) -> CuponDisponibilidadPos:
    """
    Indica si el POS debe mostrar la opción de aplicar cupón.

    Criterio: marketing habilitado en el plan y al menos un programa de visitas
    activo configurado en Servicio al cliente.
    """
    cupo = obtener_cupo_marketing(empresa_id)
    marketing_activo = bool(cupo.activo)
    if not marketing_activo:
        return {
            "habilitado": False,
            "marketing_activo": False,
            "programas_activos": False,
            "campanas_activas": False,
        }

    programas_activos = ProgramaCuponVisita.objects.filter(activo=True).exists()
    campanas_activas = False
    habilitado = programas_activos

    return {
        "habilitado": habilitado,
        "marketing_activo": marketing_activo,
        "programas_activos": programas_activos,
        "campanas_activas": campanas_activas,
    }
