"""Contrato común de un tool MCP.

Un tool declara su nombre, su descripción para el modelo, el esquema de entrada y
los permisos que exige. La ejecución recibe el contexto ya resuelto: usuario,
empresa activa y scopes concedidos.
"""

from __future__ import annotations

import abc
from typing import Any


class McpTool(abc.ABC):
    nombre: str
    descripcion: str
    esquema_entrada: dict[str, Any]
    scope_requerido: str
    scopes_requeridos: tuple[str, ...] = ()
    permisos_requeridos: tuple[str, ...] = ()

    @abc.abstractmethod
    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        """Devuelve un dict con las claves 'datos' y 'resumen'."""

    def scopes_necesarios(self) -> tuple[str, ...]:
        if self.scopes_requeridos:
            return self.scopes_requeridos
        return (self.scope_requerido,)

    def a_declaracion(self) -> dict[str, Any]:
        return {
            "name": self.nombre,
            "description": self.descripcion,
            "inputSchema": self.esquema_entrada,
        }
