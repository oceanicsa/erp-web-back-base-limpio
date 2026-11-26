"""Tools de consulta del catálogo de productos."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.permisos import PERMISO_VER_PRECIOS, PERMISO_VER_PRODUCTOS
from ewoa.mcp.selectors import productos as selector_productos
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_limite
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)


class BuscarProductos(McpTool):
    nombre = "buscar_productos"
    descripcion = (
        "Busca productos del catálogo por nombre, código o referencia. "
        "Filtra por grupo, subgrupo, tipo inventario, kit o manejo de existencias. "
        "Devuelve código, descripción, unidad de medida y, si el usuario tiene "
        "permiso, el precio de venta. Soporta paginación con offset."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "texto": {
                "type": "string",
                "description": "Fragmento del nombre, código o referencia.",
            },
            "solo_activos": {"type": "boolean", "default": True},
            "grupo_id": {"type": "integer"},
            "subgrupo_id": {"type": "integer"},
            "tipo_inventario_id": {"type": "integer"},
            "es_kit": {"type": "boolean"},
            "maneja_existencias": {"type": "boolean"},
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
        contexto.exigir_permiso(PERMISO_VER_PRODUCTOS)

        texto = (argumentos.get("texto") or "").strip()
        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))
        puede_ver_precios = contexto.tiene_permiso(PERMISO_VER_PRECIOS)

        consulta = selector_productos.buscar(
            texto,
            solo_activos=argumentos.get("solo_activos", True),
            grupo_id=argumentos.get("grupo_id"),
            subgrupo_id=argumentos.get("subgrupo_id"),
            tipo_inventario_id=argumentos.get("tipo_inventario_id"),
            es_kit=argumentos.get("es_kit"),
            maneja_existencias=argumentos.get("maneja_existencias"),
        )
        encontrados, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)

        productos = [
            selector_productos.serializar_producto(
                producto,
                db_alias=consulta.db,
                incluir_precio=puede_ver_precios,
                incluir_detalle=True,
            )
            for producto in encontrados
        ]

        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(productos),
            hay_mas=hay_mas,
        )

        return {
            "datos": {
                "productos": productos,
                "precios_ocultos": not puede_ver_precios,
                **paginacion,
            },
            "resumen": self._resumen(len(productos), texto, hay_mas, contexto),
        }

    def _resumen(self, cantidad: int, texto: str, hay_mas: bool, contexto: Any) -> str:
        if cantidad == 0:
            criterio = f" que coincidan con '{texto}'" if texto else ""
            return (
                f"No se encontraron productos{criterio} "
                f"en {contexto.empresa_nombre}."
            )

        sufijo = " Hay más resultados disponibles." if hay_mas else ""
        criterio = f" que coinciden con '{texto}'" if texto else ""
        return (
            f"Se encontraron {cantidad} productos{criterio} "
            f"en {contexto.empresa_nombre}.{sufijo}"
        )
