"""Constantes del servidor MCP Oceanic IA."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import (
    LIMITE_FILAS_MAXIMO,
    LIMITE_FILAS_POR_DEFECTO,
    PROTOCOL_VERSION,
)

__all__ = [
    "PROTOCOL_VERSION",
    "LIMITE_FILAS_MAXIMO",
    "LIMITE_FILAS_POR_DEFECTO",
    "SCOPES_SOPORTADOS",
    "ETIQUETAS_SCOPES",
    "NOMBRE_SERVIDOR",
]

NOMBRE_SERVIDOR = "oceanic-erp-ia"

SCOPES_SOPORTADOS = frozenset(
    {
        "erp:productos:read",
        "erp:productos:write",
        "erp:terceros:read",
        "erp:terceros:write",
        "erp:documentos:read",
        "erp:documentos:write",
        "erp:movimientos:read",
        "erp:cartera:read",
        "erp:informes:execute",
        "erp:consultas:sql",
    }
)

ETIQUETAS_SCOPES: dict[str, dict[str, Any]] = {
    "erp:productos:read": {
        "titulo": "Consultar productos",
        "resumen": "Catálogo, precios e inventario.",
        "detalle": "Búsqueda, ficha y existencias.",
        "ejemplos": ["Buscar producto por código"],
        "areas": ["Productos"],
    },
    "erp:productos:write": {
        "titulo": "Gestionar productos",
        "resumen": "Crear y actualizar productos.",
        "detalle": "Altas y cambios con confirmación explícita.",
        "ejemplos": ["Crear producto nuevo"],
        "areas": ["Productos"],
    },
    "erp:terceros:read": {
        "titulo": "Consultar terceros",
        "resumen": "Clientes y proveedores.",
        "detalle": "Búsqueda y ficha enriquecida.",
        "ejemplos": ["Buscar cliente por NIT"],
        "areas": ["Terceros"],
    },
    "erp:terceros:write": {
        "titulo": "Gestionar terceros",
        "resumen": "Crear y actualizar terceros.",
        "detalle": "Mismas validaciones que el ERP web.",
        "ejemplos": ["Registrar proveedor"],
        "areas": ["Terceros"],
    },
    "erp:documentos:read": {
        "titulo": "Consultar documentos",
        "resumen": "Facturas, cotizaciones, remisiones y notas.",
        "detalle": "Listados, detalle y PDF de impresión.",
        "ejemplos": ["Facturas de venta del mes"],
        "areas": ["Documentos"],
    },
    "erp:documentos:write": {
        "titulo": "Gestionar documentos",
        "resumen": "Crear, actualizar y anular documentos.",
        "detalle": "Confirmación obligatoria en cada cambio.",
        "ejemplos": ["Crear factura de venta"],
        "areas": ["Documentos"],
    },
    "erp:movimientos:read": {
        "titulo": "Movimientos (compat.)",
        "resumen": "Alias de consultas de facturas.",
        "detalle": "Herramientas heredadas del MCP lectura.",
        "ejemplos": [],
        "areas": ["Documentos"],
    },
    "erp:cartera:read": {
        "titulo": "CxC y CxP",
        "resumen": "Saldos y antigüedad.",
        "detalle": "Consultas de cartera.",
        "ejemplos": ["Saldos por cobrar"],
        "areas": ["Cartera"],
    },
    "erp:informes:execute": {
        "titulo": "Informes y reportes",
        "resumen": "Generar informes del ERP con PDF.",
        "detalle": "Catálogo alineado a OceanicIA.",
        "ejemplos": ["Resumen de ventas en PDF"],
        "areas": ["Informes"],
    },
    "erp:consultas:sql": {
        "titulo": "Consultas SQL de solo lectura",
        "resumen": "SELECT validado sobre datos de la empresa.",
        "detalle": "Mismas reglas de seguridad que OceanicIA.",
        "ejemplos": ["Ventas del día en SQL"],
        "areas": ["Análisis"],
    },
}

PREFIJO_CACHE_CONFIRMACION = "mcp_oceanic:confirm:"
VIGENCIA_CONFIRMACION_SEGUNDOS = 300
PREFIJO_CACHE_PDF = "mcp_oceanic:pdf:"
VIGENCIA_PDF_SEGUNDOS = 900
