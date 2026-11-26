"""Tools de detalle por ID (producto, factura, tercero, existencias)."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.permisos import (
    PERMISO_VER_COSTOS,
    PERMISO_VER_DOCUMENTOS,
    PERMISO_VER_PRECIOS,
    PERMISO_VER_PRODUCTOS,
    PERMISO_VER_TERCEROS,
)
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.selectors import documentos as selector_documentos
from ewoa.mcp.selectors import inventario as selector_inventario
from ewoa.mcp.selectors import productos as selector_productos
from ewoa.mcp.selectors import tercero_resumen
from ewoa.mcp.selectors import terceros as selector_terceros
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import (
    normalizar_id_obligatorio,
    normalizar_limite,
    parsear_entero,
)
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)


class ObtenerProducto(McpTool):
    nombre = "obtener_producto"
    descripcion = (
        "Ficha completa de un producto por id: clasificación, precios, códigos de "
        "barra y existencias por bodega del último periodo de saldos."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "producto_id": {"type": "integer"},
        },
        "required": ["producto_id"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_PRODUCTOS)

        producto_id = normalizar_id_obligatorio(
            argumentos.get("producto_id"),
            nombre="producto_id",
        )

        producto = selector_productos.obtener_por_id(producto_id)
        if producto is None:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"No existe el producto con id {producto_id}.",
                datos={"producto_id": producto_id},
            )

        puede_ver_precios = contexto.tiene_permiso(PERMISO_VER_PRECIOS)
        puede_ver_costos = contexto.tiene_permiso(PERMISO_VER_COSTOS)
        ficha = selector_productos.serializar_producto(
            producto,
            incluir_precio=True,
            incluir_detalle=True,
            incluir_costo=puede_ver_costos,
        )
        if not puede_ver_precios:
            ficha.pop("precio", None)
            ficha.pop("precios", None)
            ficha["precios_ocultos"] = True
        if not puede_ver_costos:
            ficha["costos_ocultos"] = True

        existencias = selector_inventario.existencias_producto(
            producto.id,
            incluir_costo=puede_ver_costos,
        )
        ficha["existencias"] = existencias
        ficha["saldo_total"] = sum(e["saldo"] for e in existencias)

        return {
            "datos": {"producto": ficha},
            "resumen": (
                f"Producto {producto.codigo} — {producto.descripcion} "
                f"({len(existencias)} bodegas con saldo) en {contexto.empresa_nombre}."
            ),
        }


class ObtenerFactura(McpTool):
    nombre = "obtener_factura"
    descripcion = (
        "Detalle de un documento por id: cabecera, totales, estado DIAN/pago "
        "y líneas con producto, cantidad, precio y costo."
    )
    scope_requerido = "erp:movimientos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "documento_id": {"type": "integer"},
        },
        "required": ["documento_id"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

        documento_id = normalizar_id_obligatorio(
            argumentos.get("documento_id"),
            nombre="documento_id",
        )

        documento = selector_documentos.obtener_por_id(documento_id, incluir_items=True)
        if documento is None:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"No existe el documento con id {documento_id}.",
                datos={"documento_id": documento_id},
            )

        puede_ver_costos = contexto.tiene_permiso(PERMISO_VER_COSTOS)
        detalle = selector_documentos.serializar_documento_detalle(
            documento,
            incluir_costo=puede_ver_costos,
        )
        if not puede_ver_costos:
            detalle["costos_ocultos"] = True
        return {
            "datos": {"documento": detalle},
            "resumen": (
                f"{detalle['tipo_documento']} {detalle['prefijo']}-"
                f"{detalle['numero_documento']} — {detalle['cantidad_lineas']} líneas, "
                f"total {detalle['total']:,.2f} en {contexto.empresa_nombre}."
            ),
        }


class ObtenerTercero(McpTool):
    nombre = "obtener_tercero"
    descripcion = (
        "Ficha enriquecida de un tercero por id. Opcionalmente incluye resumen "
        "de ventas, compras y cartera CxC de los últimos N días."
    )
    scope_requerido = "erp:terceros:read"
    scopes_requeridos = ("erp:terceros:read",)
    permisos_requeridos = (PERMISO_VER_TERCEROS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "tercero_id": {"type": "integer"},
            "incluir_resumen": {"type": "boolean", "default": False},
            "dias_resumen": {
                "type": "integer",
                "minimum": 1,
                "maximum": 365,
                "default": 90,
            },
        },
        "required": ["tercero_id"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_TERCEROS)

        tercero_id = normalizar_id_obligatorio(
            argumentos.get("tercero_id"),
            nombre="tercero_id",
        )

        tercero = selector_terceros.obtener_por_id(tercero_id)
        if tercero is None:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"No existe el tercero con id {tercero_id}.",
                datos={"tercero_id": tercero_id},
            )

        ficha = selector_terceros.serializar_tercero(tercero, incluir_detalle=True)
        datos: dict[str, Any] = {"tercero": ficha}

        if argumentos.get("incluir_resumen"):
            for scope in ("erp:movimientos:read", "erp:cartera:read"):
                if scope not in contexto.scopes:
                    datos["resumen_no_disponible"] = (
                        f"Faltan scopes para resumen comercial: {scope}."
                    )
                    break
            else:
                contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)
                dias = parsear_entero(
                    argumentos.get("dias_resumen") or 90,
                    nombre="dias_resumen",
                    minimo=1,
                    maximo=365,
                )
                datos["resumen"] = tercero_resumen.resumen_tercero(
                    tercero.id, dias=dias
                )

        return {
            "datos": datos,
            "resumen": (
                f"Tercero {tercero.identificacion} — {tercero.descripcion} "
                f"en {contexto.empresa_nombre}."
            ),
        }


class ConsultarExistencias(McpTool):
    nombre = "consultar_existencias"
    descripcion = (
        "Saldos de inventario por producto y bodega del último periodo cerrado. "
        "Filtra por producto_id, bodega_id o solo_con_stock."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "producto_id": {"type": "integer"},
            "bodega_id": {"type": "integer"},
            "solo_con_stock": {"type": "boolean", "default": False},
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

        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))
        puede_ver_costos = contexto.tiene_permiso(PERMISO_VER_COSTOS)

        consulta, periodo = selector_inventario.consultar_existencias(
            producto_id=argumentos.get("producto_id"),
            bodega_id=argumentos.get("bodega_id"),
            solo_con_stock=bool(argumentos.get("solo_con_stock", False)),
        )

        if periodo is None:
            return {
                "datos": {
                    "existencias": [],
                    "periodo": None,
                    "nota": "No hay saldos de producto registrados en este tenant.",
                    "offset": offset,
                    "limite": limite,
                    "cantidad": 0,
                    "hay_mas": False,
                },
                "resumen": (
                    f"No hay existencias registradas en {contexto.empresa_nombre}."
                ),
            }

        totales = selector_inventario.totales_existencias(consulta)
        filas_qs, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)
        filas = [
            selector_inventario.serializar_saldo(
                s,
                periodo=periodo,
                incluir_costo=puede_ver_costos,
            )
            for s in filas_qs
        ]
        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(filas),
            hay_mas=hay_mas,
        )

        return {
            "datos": {
                "existencias": filas,
                "periodo": f"{periodo[0]}-{periodo[1]:02d}",
                "totales_filtrados": totales,
                "costos_ocultos": not puede_ver_costos,
                **paginacion,
            },
            "resumen": (
                f"Existencias periodo {periodo[0]}-{periodo[1]:02d}: "
                f"{len(filas)} filas (saldo filtrado {totales['saldo_total']:,.2f}) "
                f"en {contexto.empresa_nombre}."
            ),
        }
