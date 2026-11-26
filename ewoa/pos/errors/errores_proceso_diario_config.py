"""Conflictos al cambiar configuración de proceso diario."""

from rest_framework import status
from rest_framework.exceptions import APIException


class ProcesoDiarioConfigPermissionError(APIException):
    """Solo administradores pueden cambiar el modo retail / restaurante."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "CONFIG_PROCESO_DIARIO_SOLO_ADMIN"

    def __init__(self):
        super().__init__(
            detail={
                "message": (
                    "Solo un administrador puede cambiar el tipo de operación."
                ),
                "errors": [
                    {
                        "code": "CONFIG_PROCESO_DIARIO_SOLO_ADMIN",
                        "message": (
                            "Solo un administrador puede elegir entre tienda "
                            "y restaurante."
                        ),
                        "solution": (
                            "Pida a un usuario administrador que actualice "
                            "Configuración general → Proceso diario."
                        ),
                        "field": "proceso_diario_tipo_operacion",
                    }
                ],
            }
        )


class ProcesoDiarioConfigConflictError(APIException):
    """No se puede cambiar la configuración en el estado actual."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "CONFIG_PROCESO_DIARIO"

    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str | None = None,
    ):
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": code,
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            }
        )
