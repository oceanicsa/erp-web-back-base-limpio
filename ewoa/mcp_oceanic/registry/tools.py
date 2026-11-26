"""Catálogo de tools del servidor MCP Oceanic IA."""

from __future__ import annotations

from ewoa.mcp.tools.base import McpTool

_TOOLS: dict[str, McpTool] = {}


def registrar(tool: McpTool) -> None:
    if tool.nombre in _TOOLS:
        return
    _TOOLS[tool.nombre] = tool


def obtener(nombre: str) -> McpTool | None:
    return _TOOLS.get(nombre)


def listar_registrados() -> list[McpTool]:
    return list(_TOOLS.values())


def listar_para(scopes: frozenset[str]) -> list[McpTool]:
    if isinstance(scopes, str):
        raise TypeError("Los scopes deben ser un conjunto, no una cadena.")
    return [
        tool
        for tool in _TOOLS.values()
        if all(scope in scopes for scope in tool.scopes_necesarios())
    ]
