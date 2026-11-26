"""Permisos Django para tools MCP Oceanic IA."""

from ewoa.mcp.permisos import (
    PERMISO_VER_DOCUMENTOS,
    PERMISO_VER_PRECIOS,
    PERMISO_VER_PRODUCTOS,
    PERMISO_VER_TERCEROS,
)

PERMISO_ADD_PRODUCTO = "inventory.add_producto"
PERMISO_CHANGE_PRODUCTO = "inventory.change_producto"
PERMISO_ADD_TERCERO = "common.add_tercero"
PERMISO_CHANGE_TERCERO = "common.change_tercero"
PERMISO_ADD_DOCUMENTO = "inventory.add_documento"
PERMISO_CHANGE_DOCUMENTO = "inventory.change_documento"
PERMISO_DELETE_DOCUMENTO = "inventory.delete_documento"
PERMISO_USE_SQL = "ia.use_agente_ia"

__all__ = [
    "PERMISO_VER_DOCUMENTOS",
    "PERMISO_VER_PRECIOS",
    "PERMISO_VER_PRODUCTOS",
    "PERMISO_VER_TERCEROS",
    "PERMISO_ADD_PRODUCTO",
    "PERMISO_CHANGE_PRODUCTO",
    "PERMISO_ADD_TERCERO",
    "PERMISO_CHANGE_TERCERO",
    "PERMISO_ADD_DOCUMENTO",
    "PERMISO_CHANGE_DOCUMENTO",
    "PERMISO_DELETE_DOCUMENTO",
    "PERMISO_USE_SQL",
]
