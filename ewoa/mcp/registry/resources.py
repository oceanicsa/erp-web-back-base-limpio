"""Catálogo de resources MCP disponibles."""

from __future__ import annotations

from ewoa.mcp.resources.base import McpResource

_RESOURCES: dict[str, McpResource] = {}


def registrar(recurso: McpResource) -> None:
    if recurso.uri in _RESOURCES:
        return
    _RESOURCES[recurso.uri] = recurso


def obtener(uri: str) -> McpResource | None:
    return _RESOURCES.get(uri)


def listar_para(scopes: frozenset[str]) -> list[McpResource]:
    if isinstance(scopes, str):
        raise TypeError("Los scopes deben ser un conjunto, no una cadena.")
    return [
        recurso
        for recurso in _RESOURCES.values()
        if all(scope in scopes for scope in recurso.scopes_necesarios())
    ]
