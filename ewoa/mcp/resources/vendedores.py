"""Resource erp://vendedores."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_VENDEDORES
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.selectors import catalogos as selector_catalogos

PERMISO_VER_VENDEDORES = "common.view_vendedores"

_ESQUEMA = {
    "campos": [
        "id",
        "nombre",
        "identificacion",
        "telefono",
        "email",
        "porcentaje_comision",
        "activo",
    ],
    "nota": "Lista completa de vendedores activos (sin contraseñas).",
}


class ResourceVendedores(McpResource):
    uri = URI_VENDEDORES
    nombre = "Vendedores"
    descripcion = "Lista de vendedores activos para filtrar facturas por vendedor_id."
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_VENDEDORES,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_VENDEDORES)

        consulta = selector_catalogos.listar_vendedores(solo_activos=True)
        filas = [
            selector_catalogos.serializar_vendedor(v, db_alias=consulta.db)
            for v in consulta
        ]

        return {
            "empresa": contexto.empresa_nombre,
            "esquema": _ESQUEMA,
            "total_activos": len(filas),
            "vendedores": filas,
        }
