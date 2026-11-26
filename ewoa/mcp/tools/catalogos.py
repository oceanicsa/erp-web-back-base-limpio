"""Tools de catálogos auxiliares (formas de pago, vendedores)."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.selectors import catalogos as selector_catalogos
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_limite
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)

PERMISO_VER_FORMAS_PAGO = "inventory.view_formadepago"
PERMISO_VER_VENDEDORES = "common.view_vendedores"


class ListarFormasPago(McpTool):
    nombre = "listar_formas_pago"
    descripcion = (
        "Lista formas de pago del ERP con filtros por ventas/compras y búsqueda "
        "por texto. Devuelve id, descripción, método DIAN y flags de uso."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_FORMAS_PAGO,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "solo_activas": {"type": "boolean", "default": True},
            "para_ventas": {"type": "boolean"},
            "para_compras": {"type": "boolean"},
            "texto": {
                "type": "string",
                "description": "Búsqueda parcial en descripción.",
            },
            "offset": {"type": "integer", "minimum": 0, "default": 0},
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_FORMAS_PAGO)

        solo_activas = argumentos.get("solo_activas", True)
        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))

        consulta = selector_catalogos.listar_formas_pago(
            solo_activas=solo_activas,
            para_ventas=argumentos.get("para_ventas"),
            para_compras=argumentos.get("para_compras"),
            texto=(argumentos.get("texto") or "").strip(),
        )
        filas_qs, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)
        filas = [
            selector_catalogos.serializar_forma_pago(f, db_alias=consulta.db)
            for f in filas_qs
        ]
        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(filas),
            hay_mas=hay_mas,
        )

        return {
            "datos": {"formas_pago": filas, **paginacion},
            "resumen": (
                f"Hay {len(filas)} formas de pago "
                f"{'activas' if solo_activas else 'registradas'} "
                f"en {contexto.empresa_nombre}."
            ),
        }


class ListarVendedores(McpTool):
    nombre = "listar_vendedores"
    descripcion = (
        "Lista vendedores del ERP con búsqueda por nombre. "
        "Devuelve id, nombre, identificación, contacto y comisión."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_VENDEDORES,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "solo_activos": {"type": "boolean", "default": True},
            "texto": {"type": "string", "description": "Búsqueda parcial en nombre."},
            "offset": {"type": "integer", "minimum": 0, "default": 0},
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_VENDEDORES)

        solo_activos = argumentos.get("solo_activos", True)
        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))

        consulta = selector_catalogos.listar_vendedores(
            solo_activos=solo_activos,
            texto=(argumentos.get("texto") or "").strip(),
        )
        filas_qs, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)
        filas = [
            selector_catalogos.serializar_vendedor(v, db_alias=consulta.db)
            for v in filas_qs
        ]
        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(filas),
            hay_mas=hay_mas,
        )

        return {
            "datos": {"vendedores": filas, **paginacion},
            "resumen": (
                f"Hay {len(filas)} vendedores "
                f"{'activos' if solo_activos else 'registrados'} "
                f"en {contexto.empresa_nombre}."
            ),
        }
