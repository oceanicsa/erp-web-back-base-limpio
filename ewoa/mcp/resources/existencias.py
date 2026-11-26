"""Resource erp://existencias."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_EXISTENCIAS
from ewoa.mcp.permisos import PERMISO_VER_COSTOS, PERMISO_VER_PRODUCTOS
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.schemas.inventario import ESQUEMA_COMPLETO
from ewoa.mcp.selectors import inventario as selector_inventario

MUESTRA = 20


class ResourceExistencias(McpResource):
    uri = URI_EXISTENCIAS
    nombre = "Existencias por bodega"
    descripcion = (
        "Esquema de saldos de inventario, periodo vigente y muestra de productos "
        "con stock en bodegas."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_PRODUCTOS)

        consulta, periodo = selector_inventario.consultar_existencias(
            solo_con_stock=True
        )
        total = consulta.count()
        puede_ver_costos = contexto.tiene_permiso(PERMISO_VER_COSTOS)
        muestra_qs = list(consulta[:MUESTRA])

        return {
            "empresa": contexto.empresa_nombre,
            "esquema": ESQUEMA_COMPLETO,
            "periodo": f"{periodo[0]}-{periodo[1]:02d}" if periodo else None,
            "total_filas_con_stock": total,
            "costos_ocultos": not puede_ver_costos,
            "muestra": [
                selector_inventario.serializar_saldo(
                    s,
                    periodo=periodo,
                    incluir_costo=puede_ver_costos,
                )
                for s in muestra_qs
            ],
            "nota": (
                f"Muestra de {min(MUESTRA, total)} filas con stock. "
                "Usa consultar_existencias o obtener_producto para detalle."
            ),
        }
