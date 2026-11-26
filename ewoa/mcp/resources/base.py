"""Contrato común de un resource MCP (solo lectura)."""

from __future__ import annotations

import abc
import json
from typing import Any


class McpResource(abc.ABC):
    uri: str
    nombre: str
    descripcion: str
    mime_type: str = "application/json"
    scope_requerido: str
    scopes_requeridos: tuple[str, ...] = ()
    permisos_requeridos: tuple[str, ...] = ()

    def scopes_necesarios(self) -> tuple[str, ...]:
        if self.scopes_requeridos:
            return self.scopes_requeridos
        return (self.scope_requerido,)

    @abc.abstractmethod
    def leer(self, contexto: Any) -> dict[str, Any]:
        """Devuelve el payload JSON del resource (esquema, conteos, muestra)."""

    def a_declaracion(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.nombre,
            "description": self.descripcion,
            "mimeType": self.mime_type,
        }

    def a_contenido(self, contexto: Any) -> dict[str, Any]:
        datos = self.leer(contexto)
        return {
            "uri": self.uri,
            "mimeType": self.mime_type,
            "text": json.dumps(datos, ensure_ascii=False, default=str),
        }
