"""Resource erp://productos."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_PRODUCTOS
from ewoa.mcp.permisos import (
    PERMISO_VER_COSTOS,
    PERMISO_VER_PRECIOS,
    PERMISO_VER_PRODUCTOS,
)
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.schemas.productos import ESQUEMA_COMPLETO
from ewoa.mcp.selectors import productos as selector_productos

MUESTRA = 20


class ResourceProductos(McpResource):
    uri = URI_PRODUCTOS
    nombre = "Catálogo de productos"
    descripcion = (
        "Esquema completo del catálogo con tablas relacionadas (precios, grupos, "
        "impuestos, códigos de barras), conteo total y muestra enriquecida."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_PRODUCTOS)

        base = selector_productos.listar_activos()
        total = base.count()
        muestra = list(base[:MUESTRA])

        return {
            "empresa": contexto.empresa_nombre,
            "esquema": ESQUEMA_COMPLETO,
            "total_activos": total,
            "muestra": [
                selector_productos.serializar_producto(
                    p,
                    db_alias=base.db,
                    incluir_precio=contexto.tiene_permiso(PERMISO_VER_PRECIOS),
                    incluir_detalle=True,
                    incluir_costo=contexto.tiene_permiso(PERMISO_VER_COSTOS),
                )
                for p in muestra
            ],
            "nota": (
                f"Muestra de {min(MUESTRA, total)} de {total} productos activos. "
                "Usa buscar_productos o analizar_productos para consultas avanzadas."
            ),
        }
