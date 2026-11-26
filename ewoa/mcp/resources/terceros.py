"""Resource erp://terceros (clientes y proveedores)."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_TERCEROS
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.schemas.terceros import ESQUEMA_COMPLETO
from ewoa.mcp.selectors import terceros as selector_terceros
from ewoa.mcp.utils.db_schema import campos_disponibles

PERMISO_VER_TERCEROS = "common.view_tercero"
MUESTRA = 20


class ResourceTerceros(McpResource):
    uri = URI_TERCEROS
    nombre = "Clientes y proveedores"
    descripcion = (
        "Esquema de terceros, conteos por tipo y muestra. "
        "es_cliente=True indica cliente; es_proveedor=True indica proveedor."
    )
    scope_requerido = "erp:terceros:read"
    permisos_requeridos = (PERMISO_VER_TERCEROS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_TERCEROS)

        base = selector_terceros.listar_todos()
        total = base.count()

        tercero_cols = campos_disponibles(
            base.db,
            base.model._meta.db_table,
            ("es_cliente", "es_proveedor"),
        )
        total_clientes = (
            base.filter(es_cliente=True).count() if "es_cliente" in tercero_cols else 0
        )
        total_proveedores = (
            base.filter(es_proveedor=True).count()
            if "es_proveedor" in tercero_cols
            else 0
        )

        muestra = list(base[:MUESTRA])

        return {
            "empresa": contexto.empresa_nombre,
            "esquema": ESQUEMA_COMPLETO,
            "total": total,
            "total_clientes": total_clientes,
            "total_proveedores": total_proveedores,
            "muestra": [
                selector_terceros.serializar_tercero(
                    t, db_alias=base.db, incluir_detalle=True
                )
                for t in muestra
            ],
            "nota": f"Muestra de {min(MUESTRA, total)} de {total} terceros.",
        }
