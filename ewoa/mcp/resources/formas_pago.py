"""Resource erp://formas-pago."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_FORMAS_PAGO
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.selectors import catalogos as selector_catalogos

PERMISO_VER_FORMAS_PAGO = "inventory.view_formadepago"

_ESQUEMA = {
    "campos": [
        "id",
        "descripcion",
        "para_ventas",
        "para_compras",
        "es_efectivo",
        "metodo_pago_dian",
    ],
    "nota": "Lista completa de formas de pago activas.",
}


class ResourceFormasPago(McpResource):
    uri = URI_FORMAS_PAGO
    nombre = "Formas de pago"
    descripcion = (
        "Formas de pago activas del ERP. "
        "para_ventas/para_compras indican uso en FV o FC (si la BD los tiene)."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_FORMAS_PAGO,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_FORMAS_PAGO)

        consulta = selector_catalogos.listar_formas_pago(solo_activas=True)
        filas = [
            selector_catalogos.serializar_forma_pago(f, db_alias=consulta.db)
            for f in consulta
        ]

        return {
            "empresa": contexto.empresa_nombre,
            "esquema": _ESQUEMA,
            "total_activas": len(filas),
            "formas_pago": filas,
        }
