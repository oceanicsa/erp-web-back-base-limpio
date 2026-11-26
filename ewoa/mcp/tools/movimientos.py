"""Tools de consulta de movimientos (documentos)."""

from __future__ import annotations

from datetime import date
from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.security.periodos import resolver_rango_fechas
from ewoa.mcp.selectors import documentos as selector_documentos
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_limite
from ewoa.mcp.utils.fechas import parsear_fecha_argumento
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)

PERMISO_VER_DOCUMENTOS = "inventory.view_documento"


class ConsultarFacturas(McpTool):
    nombre = "consultar_facturas"
    descripcion = (
        "Lista facturas y notas de venta o compra en un periodo. "
        "Filtra por tercero, vendedor, producto, prefijo, número, forma de pago, "
        "estado de pago o estado DIAN. Incluye totales consolidados del filtro "
        "y paginación con offset."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "clase": {
                "type": "string",
                "enum": ["venta", "compra"],
                "default": "venta",
            },
            "periodo": {
                "type": "string",
                "description": (
                    "Periodo relativo: hoy, ayer, esta_semana, este_mes, mes_pasado, "
                    "ultimos_30_dias, este_trimestre, este_anio, anio_pasado."
                ),
            },
            "fecha_desde": {
                "type": "string",
                "description": "Fecha inicial YYYY-MM-DD (alternativa a periodo).",
            },
            "fecha_hasta": {
                "type": "string",
                "description": "Fecha final YYYY-MM-DD (alternativa a periodo).",
            },
            "tercero_id": {"type": "integer"},
            "vendedor_id": {"type": "integer"},
            "producto_id": {"type": "integer"},
            "numero_documento": {"type": "integer"},
            "prefijo": {"type": "string"},
            "forma_de_pago_id": {"type": "integer"},
            "estado_pago": {
                "type": "string",
                "description": "Sin pagar, Pagado o valor numérico del enum.",
            },
            "estado_dian": {
                "type": "string",
                "description": "Sin enviar, Enviado, Error, etc. o valor numérico.",
            },
            "incluir_anuladas": {"type": "boolean", "default": False},
            "orden": {
                "type": "string",
                "enum": ["fecha_desc", "fecha_asc"],
                "default": "fecha_desc",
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
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

        clase = (argumentos.get("clase") or "venta").strip().lower()
        if clase not in {"venta", "compra"}:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "clase debe ser venta o compra.",
            )

        fecha_desde = parsear_fecha_argumento(argumentos.get("fecha_desde"))
        fecha_hasta = parsear_fecha_argumento(argumentos.get("fecha_hasta"))
        inicio, fin = resolver_rango_fechas(
            periodo=argumentos.get("periodo"),
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
        )

        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))

        try:
            consulta = selector_documentos.consultar_facturas(
                clase=clase,
                fecha_desde=inicio,
                fecha_hasta=fin,
                tercero_id=argumentos.get("tercero_id"),
                vendedor_id=argumentos.get("vendedor_id"),
                producto_id=argumentos.get("producto_id"),
                numero_documento=argumentos.get("numero_documento"),
                prefijo=argumentos.get("prefijo"),
                forma_de_pago_id=argumentos.get("forma_de_pago_id"),
                estado_pago=argumentos.get("estado_pago"),
                estado_dian=argumentos.get("estado_dian"),
                incluir_anuladas=bool(argumentos.get("incluir_anuladas", False)),
                orden=argumentos.get("orden") or "fecha_desc",
            )
        except ValueError as error:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                str(error),
            ) from error

        totales = selector_documentos.totales_facturas(consulta)
        encontrados, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)

        facturas = [
            selector_documentos.serializar_documento(documento)
            for documento in encontrados
        ]

        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(facturas),
            hay_mas=hay_mas,
        )

        return {
            "datos": {
                "facturas": facturas,
                "totales": totales,
                "fecha_desde": inicio.isoformat(),
                "fecha_hasta": fin.isoformat(),
                "clase": clase,
                **paginacion,
            },
            "resumen": self._resumen(
                len(facturas), clase, inicio, fin, totales, hay_mas, contexto
            ),
        }

    def _resumen(
        self,
        cantidad: int,
        clase: str,
        inicio: date,
        fin: date,
        totales: dict[str, Any],
        hay_mas: bool,
        contexto: Any,
    ) -> str:
        if cantidad == 0:
            return (
                f"No hay documentos de {clase} entre {inicio} y {fin} "
                f"en {contexto.empresa_nombre}."
            )

        sufijo = " Hay más resultados disponibles." if hay_mas else ""
        return (
            f"Se encontraron {totales['cantidad']} documentos de {clase} "
            f"entre {inicio} y {fin} por {totales['sum_total']:,.2f} "
            f"en {contexto.empresa_nombre} (mostrando {cantidad}).{sufijo}"
        )
