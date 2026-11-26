"""Errores del protocolo MCP.

Los códigos -32700 a -32600 son del estándar JSON-RPC 2.0. El rango -32000 a
-32099 lo reserva ese mismo estándar para errores propios de cada servidor, y
ahí caen ``PERMISO_DENEGADO`` y ``LIMITE_EXCEDIDO``. ``HEADERS_NO_COINCIDEN``
lo define la revisión 2026-07-28 del protocolo MCP.
"""

from __future__ import annotations

from typing import Any


class CodigoError:
    PARSE_ERROR = -32700
    PETICION_INVALIDA = -32600
    METODO_NO_ENCONTRADO = -32601
    PARAMETROS_INVALIDOS = -32602
    ERROR_INTERNO = -32603
    HEADERS_NO_COINCIDEN = -32020
    PERMISO_DENEGADO = -32001
    LIMITE_EXCEDIDO = -32002


class ErrorMcp(Exception):
    def __init__(
        self,
        codigo: int,
        mensaje: str,
        datos: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.datos = datos

    def a_dict(self) -> dict[str, Any]:
        cuerpo: dict[str, Any] = {"code": self.codigo, "message": self.mensaje}
        if self.datos is not None:
            cuerpo["data"] = self.datos
        return cuerpo


class ErrorScopeFaltante(ErrorMcp):
    def __init__(self, scope: str) -> None:
        super().__init__(
            CodigoError.PERMISO_DENEGADO,
            (
                f"La conexión no tiene el ámbito '{scope}'. "
                "Vuelve a autorizar el asistente concediendo ese ámbito."
            ),
            datos={"scope_faltante": scope},
        )


class ErrorPermisoFaltante(ErrorMcp):
    def __init__(self, permiso: str) -> None:
        super().__init__(
            CodigoError.PERMISO_DENEGADO,
            (
                f"Tu usuario del ERP no tiene el permiso '{permiso}'. "
                "Solicítalo al administrador de tu empresa."
            ),
            datos={"permiso_faltante": permiso},
        )
