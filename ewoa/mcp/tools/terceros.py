"""Tools de consulta de terceros."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.selectors import terceros as selector_terceros
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_limite
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)

PERMISO_VER_TERCEROS = "common.view_tercero"


class BuscarTerceros(McpTool):
    nombre = "buscar_terceros"
    descripcion = (
        "Busca clientes o proveedores por identificación, razón social o nombre. "
        "Filtra por ciudad_id o vendedor_id. Devuelve identificación, razón social, "
        "ciudad, vendedor, tipo identificación y actividad económica. "
        "Úsalo antes de consultar cartera o facturas por tercero."
    )
    scope_requerido = "erp:terceros:read"
    permisos_requeridos = (PERMISO_VER_TERCEROS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "texto": {
                "type": "string",
                "description": "Fragmento de identificación, razón social o nombre.",
            },
            "tipo": {
                "type": "string",
                "enum": ["cliente", "proveedor", "ambos"],
                "default": "ambos",
            },
            "ciudad_id": {"type": "integer"},
            "vendedor_id": {"type": "integer"},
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
        contexto.exigir_permiso(PERMISO_VER_TERCEROS)

        texto = (argumentos.get("texto") or "").strip()
        ciudad_id = argumentos.get("ciudad_id")
        vendedor_id = argumentos.get("vendedor_id")

        if not texto and ciudad_id is None and vendedor_id is None:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "Indique texto, ciudad_id o vendedor_id para buscar terceros.",
            )

        tipo = (argumentos.get("tipo") or "ambos").strip().lower()
        if tipo not in {"cliente", "proveedor", "ambos"}:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "tipo debe ser cliente, proveedor o ambos.",
            )

        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))

        consulta = selector_terceros.buscar(
            texto,
            tipo=tipo,
            ciudad_id=ciudad_id,
            vendedor_id=vendedor_id,
        )
        encontrados, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)

        terceros = [
            selector_terceros.serializar_tercero(
                tercero,
                db_alias=consulta.db,
                incluir_detalle=True,
            )
            for tercero in encontrados
        ]

        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(terceros),
            hay_mas=hay_mas,
        )

        return {
            "datos": {"terceros": terceros, **paginacion},
            "resumen": self._resumen(len(terceros), texto, hay_mas, contexto),
        }

    def _resumen(self, cantidad: int, texto: str, hay_mas: bool, contexto: Any) -> str:
        if cantidad == 0:
            criterio = f" que coincidan con '{texto}'" if texto else ""
            return (
                f"No se encontraron terceros{criterio} "
                f"en {contexto.empresa_nombre}."
            )

        sufijo = " Hay más resultados disponibles." if hay_mas else ""
        criterio = f" que coinciden con '{texto}'" if texto else ""
        return (
            f"Se encontraron {cantidad} terceros{criterio} "
            f"en {contexto.empresa_nombre}.{sufijo}"
        )
