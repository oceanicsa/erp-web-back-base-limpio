"""Constantes del servidor MCP.

La versión del protocolo determina qué headers se exigen y qué forma tiene la
respuesta. Cambiarla implica revisar ``protocol/headers.py``.
"""

from __future__ import annotations

from typing import Any

PROTOCOL_VERSION = "2026-07-28"

VERSIONES_ACEPTADAS = frozenset({"2025-06-18", "2025-11-25", PROTOCOL_VERSION})

SCOPES_SOPORTADOS = frozenset(
    {
        "erp:productos:read",
        "erp:terceros:read",
        "erp:movimientos:read",
        "erp:cartera:read",
    }
)

# Metadatos amigables para la pantalla de consentimiento OAuth.
ETIQUETAS_SCOPES: dict[str, dict[str, Any]] = {
    "erp:productos:read": {
        "titulo": "Catálogo de productos",
        "resumen": "Consultar productos, precios, grupos, impuestos e inventario.",
        "detalle": (
            "Incluye la ficha del producto y tablas relacionadas: grupos, subgrupos, "
            "unidades de medida, listas de precios, códigos de barras, tarifas de IVA/INC "
            "y movimientos en facturas."
        ),
        "ejemplos": [
            "¿Cuántos productos activos hay por grupo?",
            "Busca el producto «tornillo» y muéstrame sus precios.",
            "¿Cuáles son los 10 productos más vendidos este mes?",
        ],
        "areas": ["Productos", "Precios", "Clasificación", "Impuestos"],
    },
    "erp:terceros:read": {
        "titulo": "Clientes y proveedores",
        "resumen": "Consultar terceros, contacto, ciudad y vendedor asignado.",
        "detalle": (
            "Permite buscar clientes y proveedores por identificación o razón social, "
            "ver su clasificación y datos de ubicación para cruzar con ventas, CxC o CxP."
        ),
        "ejemplos": [
            "Busca al cliente con NIT 900…",
            "¿Cuántos proveedores activos tenemos?",
            "Lista los clientes de la ciudad de Medellín.",
        ],
        "areas": ["Clientes", "Proveedores", "Ubicación", "Vendedores"],
    },
    "erp:movimientos:read": {
        "titulo": "Facturas y movimientos",
        "resumen": "Facturas de venta y compra, vendedores y formas de pago.",
        "detalle": (
            "Consulta documentos cerrados (FV, FC, notas), filtra por periodo, tercero, "
            "vendedor o producto, y obtiene estadísticas de ventas/compras por mes, "
            "cliente, vendedor o forma de pago."
        ),
        "ejemplos": [
            "Facturas de venta de este mes.",
            "Total vendido por vendedor en el trimestre.",
            "¿Qué formas de pago se usaron más en compras?",
        ],
        "areas": [
            "Facturas de venta",
            "Facturas de compra",
            "Vendedores",
            "Formas de pago",
            "Estadísticas",
        ],
    },
    "erp:cartera:read": {
        "titulo": "CxC y CxP",
        "resumen": "Cuentas por cobrar (CxC) con clientes y cuentas por pagar (CxP) con proveedores.",
        "detalle": (
            "Consulta saldos pendientes, facturas abiertas y vencimientos. Incluye análisis "
            "por antigüedad, ranking de deudores/acreedores y totales consolidados."
        ),
        "ejemplos": [
            "¿Cuánto nos debe el cliente X en CxC?",
            "Top 10 clientes con mayor saldo CxC.",
            "Facturas CxP vencidas con proveedores.",
        ],
        "areas": ["CxC", "CxP", "Antigüedad", "Saldos"],
    },
}

LIMITE_FILAS_POR_DEFECTO = 50
LIMITE_FILAS_MAXIMO = 500

URI_PRODUCTOS = "erp://productos"
URI_TERCEROS = "erp://terceros"
URI_VENDEDORES = "erp://vendedores"
URI_FORMAS_PAGO = "erp://formas-pago"
URI_FACTURAS_VENTA = "erp://facturas-venta"
URI_FACTURAS_COMPRA = "erp://facturas-compra"
URI_CARTERA_CXC = "erp://cartera-cxc"
URI_CARTERA_CXP = "erp://cartera-cxp"
URI_EXISTENCIAS = "erp://existencias"

ETIQUETAS_TOOLS: dict[str, dict[str, Any]] = {
    "buscar_productos": {
        "titulo": "Buscar productos",
        "descripcion": (
            "Encuentra productos por nombre, código o referencia. Filtra por grupo, "
            "kit o existencias. Soporta paginación con offset."
        ),
        "categoria": "Productos",
        "ejemplos": [
            "Buscar «laptop»",
            "Productos del grupo Electrónica",
            "Página 2 offset 50",
        ],
    },
    "obtener_producto": {
        "titulo": "Detalle de producto",
        "descripcion": (
            "Ficha completa por id: precios, códigos de barra y existencias por bodega."
        ),
        "categoria": "Productos",
        "ejemplos": ["Ver producto id 120 con existencias"],
    },
    "consultar_existencias": {
        "titulo": "Consultar existencias",
        "descripcion": (
            "Saldos por producto/bodega del último periodo. Filtra solo con stock."
        ),
        "categoria": "Productos",
        "ejemplos": ["Stock del producto 45", "Existencias en bodega principal"],
    },
    "analizar_productos": {
        "titulo": "Estadísticas del catálogo",
        "descripcion": (
            "Totales por grupo, IVA, kit o productos sin movimiento en un periodo."
        ),
        "categoria": "Productos",
        "ejemplos": ["Productos activos por grupo", "Sin ventas este mes"],
    },
    "buscar_terceros": {
        "titulo": "Buscar clientes y proveedores",
        "descripcion": (
            "Localiza terceros por texto, ciudad_id o vendedor_id con paginación."
        ),
        "categoria": "Terceros",
        "ejemplos": ["Cliente «Distribuidora ABC»", "Terceros del vendedor 3"],
    },
    "obtener_tercero": {
        "titulo": "Detalle de tercero",
        "descripcion": (
            "Ficha enriquecida por id. Opcional: resumen ventas/compras, CxC y CxP."
        ),
        "categoria": "Terceros",
        "ejemplos": ["Ver cliente 45 con resumen últimos 90 días"],
    },
    "analizar_terceros": {
        "titulo": "Estadísticas de terceros",
        "descripcion": "Conteo por ciudad, vendedor o tipo cliente/proveedor.",
        "categoria": "Terceros",
        "ejemplos": ["Clientes por ciudad", "Proveedores vs clientes"],
    },
    "consultar_facturas": {
        "titulo": "Consultar facturas",
        "descripcion": (
            "Lista facturas con filtros avanzados, totales consolidados y paginación."
        ),
        "categoria": "Movimientos",
        "ejemplos": ["Ventas de enero sin pagar", "Compras forma de pago 2"],
    },
    "obtener_factura": {
        "titulo": "Detalle de factura",
        "descripcion": "Cabecera + líneas con producto, cantidad, precio y costo.",
        "categoria": "Movimientos",
        "ejemplos": ["Ver factura id 1001 con items"],
    },
    "analizar_documentos": {
        "titulo": "Estadísticas de ventas y compras",
        "descripcion": (
            "Agrega por mes, tercero, vendedor, forma de pago o producto. "
            "Opción comparar_periodos para variación MoM."
        ),
        "categoria": "Movimientos",
        "ejemplos": [
            "Ventas por mes este año",
            "Comparar este mes vs anterior",
            "Top productos vendidos",
        ],
    },
    "analizar_vendedores": {
        "titulo": "Rendimiento de vendedores",
        "descripcion": ("Ventas, comisión estimada y clientes asignados por vendedor."),
        "categoria": "Movimientos",
        "ejemplos": ["Top vendedores del trimestre"],
    },
    "analizar_formas_pago": {
        "titulo": "Participación formas de pago",
        "descripcion": "Porcentaje de ventas/compras por medio de pago en el periodo.",
        "categoria": "Movimientos",
        "ejemplos": ["Mix de formas de pago en ventas del mes"],
    },
    "consultar_cartera": {
        "titulo": "Consultar CxC y CxP",
        "descripcion": (
            "Saldos pendientes de CxC y CxP con filtros de vencimiento y paginación."
        ),
        "categoria": "CxC y CxP",
        "ejemplos": ["Solo vencidos en CxC", "Saldo CxP del proveedor 45"],
    },
    "analizar_cartera": {
        "titulo": "Análisis de CxC y CxP",
        "descripcion": (
            "Por tercero, antigüedad o vendedor en CxC. Buckets de vencimiento en CxP."
        ),
        "categoria": "CxC y CxP",
        "ejemplos": ["Antigüedad CxC", "CxC por vendedor", "CxP vencida por proveedor"],
    },
    "listar_formas_pago": {
        "titulo": "Formas de pago",
        "descripcion": (
            "Lista medios de pago configurados: efectivo, crédito, transferencia, etc."
        ),
        "categoria": "Catálogos",
        "ejemplos": ["¿Cuántas formas de pago activas hay?"],
    },
    "listar_vendedores": {
        "titulo": "Vendedores",
        "descripcion": "Lista vendedores activos con identificación y contacto.",
        "categoria": "Catálogos",
        "ejemplos": ["Vendedores activos para filtrar ventas"],
    },
}

ETIQUETAS_RESOURCES: dict[str, dict[str, Any]] = {
    URI_PRODUCTOS: {
        "titulo": "Esquema del catálogo de productos",
        "descripcion": (
            "Describe la tabla principal y todas las tablas relacionadas (precios, grupos, "
            "impuestos, códigos de barras) con una muestra de productos activos."
        ),
        "categoria": "Productos",
    },
    URI_TERCEROS: {
        "titulo": "Esquema de terceros",
        "descripcion": "Estructura de clientes/proveedores, conteos y muestra representativa.",
        "categoria": "Terceros",
    },
    URI_VENDEDORES: {
        "titulo": "Vendedores activos",
        "descripcion": "Listado de referencia de vendedores habilitados.",
        "categoria": "Catálogos",
    },
    URI_FORMAS_PAGO: {
        "titulo": "Formas de pago activas",
        "descripcion": "Medios de pago disponibles para ventas y compras.",
        "categoria": "Catálogos",
    },
    URI_FACTURAS_VENTA: {
        "titulo": "Facturas de venta (FV)",
        "descripcion": "Esquema, rango de fechas y últimas facturas de venta cerradas.",
        "categoria": "Movimientos",
    },
    URI_FACTURAS_COMPRA: {
        "titulo": "Facturas de compra (FC)",
        "descripcion": "Esquema, rango de fechas y últimas facturas de compra cerradas.",
        "categoria": "Movimientos",
    },
    URI_CARTERA_CXC: {
        "titulo": "Esquema CxC",
        "descripcion": "Estructura de cuentas por cobrar con clientes y documentos pendientes.",
        "categoria": "CxC y CxP",
    },
    URI_CARTERA_CXP: {
        "titulo": "Esquema CxP",
        "descripcion": "Estructura de cuentas por pagar con proveedores y obligaciones pendientes.",
        "categoria": "CxC y CxP",
    },
    URI_EXISTENCIAS: {
        "titulo": "Existencias por bodega",
        "descripcion": "Esquema de saldos de inventario y muestra con stock.",
        "categoria": "Productos",
    },
}

CATEGORIAS_FUNCIONES = (
    "Productos",
    "Terceros",
    "Movimientos",
    "CxC y CxP",
    "Catálogos",
)
