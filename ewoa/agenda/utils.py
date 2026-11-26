from __future__ import annotations

from datetime import date
from typing import Any, List, Mapping, Optional

from rest_framework.response import Response

from ewoa.agenda.services.disponibilidad_service import AgendaDisponibilidadService


def bodega_id_desde_params(params: Mapping[str, Any]) -> Optional[int]:
    raw = params.get("bodega_id")
    if raw is None:
        raw = params.get("sede_id")
    if raw is None or raw == "":
        return None
    return int(raw)


def disponibilidad_fechas_response(params: Mapping[str, Any]) -> Response:
    bodega_id = bodega_id_desde_params(params) or 0
    producto_id = int(params.get("producto_id", 0))
    desde_s = params.get("fecha_desde") or params.get("desde")
    hasta_s = params.get("fecha_hasta") or params.get("hasta")
    vendedor_id = params.get("vendedor_id")
    desde = date.fromisoformat(desde_s) if desde_s else date.today()
    hasta = date.fromisoformat(hasta_s) if hasta_s else desde
    vendedor = int(vendedor_id) if vendedor_id else None
    fechas, dias = AgendaDisponibilidadService.fechas_resumen(
        bodega_id=bodega_id,
        producto_id=producto_id,
        desde=desde,
        hasta=hasta,
        vendedor_id=vendedor,
    )
    return Response({"fechas": fechas, "dias": dias})


def disponibilidad_slots_response(
    params: Mapping[str, Any],
    *,
    excluir_cita_id: Optional[int] = None,
) -> Response:
    bodega_id = bodega_id_desde_params(params) or 0
    producto_id = int(params.get("producto_id", 0))
    fecha_s = params.get("fecha")
    vendedor_id = params.get("vendedor_id")
    fecha = date.fromisoformat(fecha_s) if fecha_s else date.today()
    slots = AgendaDisponibilidadService.slots(
        bodega_id=bodega_id,
        fecha=fecha,
        producto_id=producto_id,
        vendedor_id=int(vendedor_id) if vendedor_id else None,
        excluir_cita_id=excluir_cita_id,
    )
    return Response({"slots": slots})
