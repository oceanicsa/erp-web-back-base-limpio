"""Catálogo de tools MCP registrados en el servidor."""

from __future__ import annotations

from ewoa.mcp.tools.base import McpTool

_TOOLS: dict[str, McpTool] = {}


def registrar(tool: McpTool) -> None:
    if tool.nombre in _TOOLS:
        return
    _TOOLS[tool.nombre] = tool


def obtener(nombre: str) -> McpTool | None:
    return _TOOLS.get(nombre)


def listar_para(scopes: frozenset[str]) -> list[McpTool]:
    """Solo devuelve los tools cuyos scopes fueron concedidos en el token."""
    if isinstance(scopes, str):
        # Sobre una cadena, 'in' compara subcadenas: un scope concedido como
        # "erp:productos:read,erp:terceros:read" daría por otorgado cualquiera
        # de los dos y expondría tools que nadie autorizó.
        raise TypeError("Los scopes deben ser un conjunto, no una cadena.")
    return [
        tool
        for tool in _TOOLS.values()
        if all(scope in scopes for scope in tool.scopes_necesarios())
    ]
