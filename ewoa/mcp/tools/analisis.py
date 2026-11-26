"""Tools de análisis y estadísticas (solo lectura)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.permisos import (
    PERMISO_VER_DOCUMENTOS,
    PERMISO_VER_PRODUCTOS,
    PERMISO_VER_TERCEROS,
    PERMISO_VER_VENDEDORES,
)
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.security.periodos import resolver_rango_fechas
from ewoa.mcp.selectors import analisis as selector_analisis
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_limite
from ewoa.mcp.utils.fechas import parsear_fecha_argumento


class AnalizarDocumentos(McpTool):
    nombre = "analizar_documentos"
    descripcion = (
        "Estadísticas de facturas de venta o compra: agrupa por mes, tercero, vendedor, "
        "forma de pago o producto. Con comparar_periodos=true incluye variación MoM "
        "del total facturado vs. el periodo anterior equivalente."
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
            "agrupar_por": {
                "type": "string",
                "enum": ["mes", "tercero", "vendedor", "forma_pago", "producto"],
                "description": "Dimensión del análisis.",
            },
            "periodo": {"type": "string"},
            "fecha_desde": {"type": "string"},
            "fecha_hasta": {"type": "string"},
            "comparar_periodos": {"type": "boolean", "default": False},
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "required": ["agrupar_por"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

        clase = (argumentos.get("clase") or "venta").strip().lower()
        agrupar_por = (argumentos.get("agrupar_por") or "").strip().lower()
        limite = normalizar_limite(argumentos.get("limite"))

        try:
            inicio, fin = resolver_rango_fechas(
                periodo=argumentos.get("periodo"),
                fecha_desde=parsear_fecha_argumento(argumentos.get("fecha_desde")),
                fecha_hasta=parsear_fecha_argumento(argumentos.get("fecha_hasta")),
            )
            datos = selector_analisis.analizar_documentos(
                clase=clase,
                fecha_desde=inicio,
                fecha_hasta=fin,
                agrupar_por=agrupar_por,
                limite=limite,
                comparar_periodos=bool(argumentos.get("comparar_periodos", False)),
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        return {
            "datos": datos,
            "resumen": (
                f"Análisis de {clase} por {agrupar_por} entre {inicio} y {fin}: "
                f"{datos['total_grupos']} grupos en {contexto.empresa_nombre}."
            ),
        }


class AnalizarProductos(McpTool):
    nombre = "analizar_productos"
    descripcion = (
        "Resume el catálogo por grupo, subgrupo, tipo inventario, tarifa IVA, kit o "
        "estado. Con agrupar_por=sin_movimiento lista productos sin ventas en el periodo."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "agrupar_por": {
                "type": "string",
                "enum": [
                    "grupo",
                    "subgrupo",
                    "tipo_inventario",
                    "activo",
                    "tarifa_iva",
                    "es_kit",
                    "sin_movimiento",
                ],
                "default": "grupo",
            },
            "solo_activos": {"type": "boolean", "default": True},
            "periodo": {"type": "string"},
            "sin_movimiento_desde": {"type": "string"},
            "sin_movimiento_hasta": {"type": "string"},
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

        agrupar_por = (argumentos.get("agrupar_por") or "grupo").strip().lower()
        limite = normalizar_limite(argumentos.get("limite"))

        sin_desde = None
        sin_hasta = None
        if agrupar_por == "sin_movimiento":
            try:
                sin_desde, sin_hasta = resolver_rango_fechas(
                    periodo=argumentos.get("periodo"),
                    fecha_desde=parsear_fecha_argumento(
                        argumentos.get("sin_movimiento_desde")
                    ),
                    fecha_hasta=parsear_fecha_argumento(
                        argumentos.get("sin_movimiento_hasta")
                    ),
                )
            except ValueError as error:
                raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        try:
            datos = selector_analisis.analizar_productos(
                agrupar_por=agrupar_por,
                solo_activos=bool(argumentos.get("solo_activos", True)),
                limite=limite,
                sin_movimiento_desde=sin_desde,
                sin_movimiento_hasta=sin_hasta,
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        if agrupar_por == "sin_movimiento":
            resumen = (
                f"{datos['total_sin_movimiento']} productos sin ventas en el periodo "
                f"({contexto.empresa_nombre})."
            )
        else:
            resumen = (
                f"Catálogo agrupado por {agrupar_por}: {datos['total_productos']} "
                f"productos en {len(datos['grupos'])} grupos ({contexto.empresa_nombre})."
            )

        return {"datos": datos, "resumen": resumen}


class AnalizarCartera(McpTool):
    nombre = "analizar_cartera"
    descripcion = (
        "Análisis de cartera CxC o CxP: ranking por tercero, antigüedad en buckets "
        "o cartera CxC agrupada por vendedor del cliente."
    )
    scope_requerido = "erp:cartera:read"
    scopes_requeridos = ("erp:cartera:read", "erp:terceros:read")
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "tipo": {
                "type": "string",
                "enum": ["cxc", "cxp"],
                "default": "cxc",
            },
            "agrupar_por": {
                "type": "string",
                "enum": ["tercero", "antiguedad", "vendedor"],
                "default": "tercero",
            },
            "saldo_minimo": {"type": "number", "minimum": 0, "default": 0},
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
        contexto.exigir_scopes(self.scopes_requeridos)
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

        tipo = (argumentos.get("tipo") or "cxc").strip().lower()
        agrupar_por = (argumentos.get("agrupar_por") or "tercero").strip().lower()
        limite = normalizar_limite(argumentos.get("limite"))

        try:
            saldo_minimo = Decimal(str(argumentos.get("saldo_minimo", 0)))
        except (InvalidOperation, ValueError) as error:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "saldo_minimo no es un número válido.",
            ) from error

        try:
            datos = selector_analisis.analizar_cartera(
                tipo=tipo,
                agrupar_por=agrupar_por,
                saldo_minimo=saldo_minimo,
                limite=limite,
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        etiqueta_tipo = "por cobrar" if tipo == "cxc" else "por pagar"
        return {
            "datos": datos,
            "resumen": (
                f"Cartera {etiqueta_tipo} por {agrupar_por}: saldo consolidado "
                f"{datos['saldo_consolidado']:,.2f} en {contexto.empresa_nombre}."
            ),
        }


class AnalizarTerceros(McpTool):
    nombre = "analizar_terceros"
    descripcion = (
        "Estadísticas de terceros agrupadas por ciudad, vendedor asignado o tipo "
        "(cliente/proveedor)."
    )
    scope_requerido = "erp:terceros:read"
    permisos_requeridos = (PERMISO_VER_TERCEROS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "agrupar_por": {
                "type": "string",
                "enum": ["ciudad", "vendedor", "tipo"],
                "default": "ciudad",
            },
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "required": ["agrupar_por"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_TERCEROS)

        agrupar_por = (argumentos.get("agrupar_por") or "ciudad").strip().lower()
        limite = normalizar_limite(argumentos.get("limite"))

        try:
            datos = selector_analisis.analizar_terceros(
                agrupar_por=agrupar_por, limite=limite
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        return {
            "datos": datos,
            "resumen": (
                f"Terceros por {agrupar_por}: {datos['total_terceros']} registrados "
                f"en {contexto.empresa_nombre}."
            ),
        }


class AnalizarVendedores(McpTool):
    nombre = "analizar_vendedores"
    descripcion = (
        "Ventas por vendedor en un periodo: total facturado, documentos, clientes "
        "asignados y comisión estimada según porcentaje configurado."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS, PERMISO_VER_VENDEDORES)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "periodo": {"type": "string"},
            "fecha_desde": {"type": "string"},
            "fecha_hasta": {"type": "string"},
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
        contexto.exigir_permiso(PERMISO_VER_VENDEDORES)

        limite = normalizar_limite(argumentos.get("limite"))

        try:
            inicio, fin = resolver_rango_fechas(
                periodo=argumentos.get("periodo"),
                fecha_desde=parsear_fecha_argumento(argumentos.get("fecha_desde")),
                fecha_hasta=parsear_fecha_argumento(argumentos.get("fecha_hasta")),
            )
            datos = selector_analisis.analizar_vendedores(
                fecha_desde=inicio, fecha_hasta=fin, limite=limite
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        return {
            "datos": datos,
            "resumen": (
                f"Ventas por vendedor entre {inicio} y {fin}: "
                f"{datos['total_vendedores']} vendedores en {contexto.empresa_nombre}."
            ),
        }


class AnalizarFormasPago(McpTool):
    nombre = "analizar_formas_pago"
    descripcion = (
        "Participación de cada forma de pago en ventas o compras del periodo: "
        "total, cantidad de documentos y porcentaje sobre el total general."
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
            "periodo": {"type": "string"},
            "fecha_desde": {"type": "string"},
            "fecha_hasta": {"type": "string"},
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
        limite = normalizar_limite(argumentos.get("limite"))

        try:
            inicio, fin = resolver_rango_fechas(
                periodo=argumentos.get("periodo"),
                fecha_desde=parsear_fecha_argumento(argumentos.get("fecha_desde")),
                fecha_hasta=parsear_fecha_argumento(argumentos.get("fecha_hasta")),
            )
            datos = selector_analisis.analizar_formas_pago(
                clase=clase,
                fecha_desde=inicio,
                fecha_hasta=fin,
                limite=limite,
            )
        except ValueError as error:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(error)) from error

        return {
            "datos": datos,
            "resumen": (
                f"Formas de pago en {clase} entre {inicio} y {fin}: "
                f"total {datos['total_general']:,.2f} en {contexto.empresa_nombre}."
            ),
        }
