"""Contexto de una llamada MCP.

Reúne el usuario del ERP, la empresa fijada en el token y los ámbitos concedidos.
El acceso efectivo a cualquier dato es la intersección del ámbito OAuth con el
permiso Django del usuario: el ámbito no otorga nada que el usuario no tuviera ya.
"""

from __future__ import annotations

from dataclasses import dataclass

from ewoa.mcp.protocol.errores import ErrorPermisoFaltante, ErrorScopeFaltante


@dataclass(frozen=True)
class McpExecutionContext:
    usuario: object
    empresa_id: int
    client_id: str
    scopes: frozenset[str]
    jti: str

    @property
    def empresa_nombre(self) -> str:
        empresa = getattr(self.usuario, "empresa", None)
        return str(empresa) if empresa is not None else f"Empresa {self.empresa_id}"

    def exigir_scope(self, scope: str) -> None:
        if scope not in self.scopes:
            raise ErrorScopeFaltante(scope)

    def exigir_scopes(self, scopes: tuple[str, ...]) -> None:
        for scope in scopes:
            self.exigir_scope(scope)

    def tiene_permiso(self, permiso: str) -> bool:
        return bool(self.usuario.has_perm(permiso))

    def exigir_permiso(self, permiso: str) -> None:
        if not self.tiene_permiso(permiso):
            raise ErrorPermisoFaltante(permiso)
