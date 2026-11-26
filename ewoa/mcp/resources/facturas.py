"""Resources erp://facturas-venta (FV) y erp://facturas-compra (FC)."""

from __future__ import annotations

from typing import Any

from django.db.models import Max, Min

from ewoa.mcp.constants import URI_FACTURAS_COMPRA, URI_FACTURAS_VENTA
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.schemas.documentos import ESQUEMA_COMPLETO
from ewoa.mcp.selectors import documentos as selector_documentos

PERMISO_VER_DOCUMENTOS = "inventory.view_documento"
MUESTRA = 10


def _leer_facturas(contexto: Any, clase: str, etiqueta: str) -> dict[str, Any]:
    contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

    base = selector_documentos.consultar_cerrados_no_anulados(clase)
    total = base.count()
    rango = base.aggregate(
        fecha_minima=Min("fecha"),
        fecha_maxima=Max("fecha"),
    )
    recientes = list(base.order_by("-fecha", "-prefijo", "-numero_documento")[:MUESTRA])

    return {
        "empresa": contexto.empresa_nombre,
        "tipo": etiqueta,
        "esquema": ESQUEMA_COMPLETO,
        "total_cerrados": total,
        "fecha_minima": (
            rango["fecha_minima"].isoformat() if rango["fecha_minima"] else None
        ),
        "fecha_maxima": (
            rango["fecha_maxima"].isoformat() if rango["fecha_maxima"] else None
        ),
        "recientes": [
            selector_documentos.serializar_documento(
                doc, incluir_anulado=False, incluir_dian=False
            )
            for doc in recientes
        ],
        "nota": f"{MUESTRA} documentos más recientes de {total} cerrados no anulados.",
    }


class ResourceFacturasVenta(McpResource):
    uri = URI_FACTURAS_VENTA
    nombre = "Facturas de venta (FV)"
    descripcion = (
        "Esquema de facturas de venta, rango de fechas disponible "
        "y muestra de las más recientes."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        return _leer_facturas(contexto, "venta", "FV")


class ResourceFacturasCompra(McpResource):
    uri = URI_FACTURAS_COMPRA
    nombre = "Facturas de compra (FC)"
    descripcion = (
        "Esquema de facturas de compra, rango de fechas disponible "
        "y muestra de las más recientes."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        return _leer_facturas(contexto, "compra", "FC")
