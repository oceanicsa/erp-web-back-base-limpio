"""Errores de limpieza masiva de movimientos (implementación admin)."""

from rest_framework import status
from rest_framework.exceptions import APIException


def _detail(code: str, message: str, solution: str) -> dict:
    return {
        "message": message,
        "errors": [
            {
                "code": code,
                "message": message,
                "solution": solution,
                "field": "limpiar_movimientos",
            }
        ],
    }


class LimpiarMovimientosError(APIException):
    """Error base de limpieza de movimientos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "limpiar_movimientos_error"


class LimpiarMovimientosEmpresaNoEncontradaError(LimpiarMovimientosError):
    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self):
        super().__init__(
            detail=_detail(
                "LIMPMOV_002",
                "No encontramos la empresa indicada para la limpieza.",
                "Confirme que la empresa sigue registrada en el administrador y vuelva a intentar.",
            )
        )


class LimpiarMovimientosBdNoDisponibleError(LimpiarMovimientosError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    def __init__(self):
        super().__init__(
            detail=_detail(
                "LIMPMOV_003",
                "La base de datos de la empresa no está disponible en este momento.",
                "Espere unos minutos y vuelva a intentar. Si la empresa acaba de crearse, "
                "asegúrese de que el aprovisionamiento haya finalizado.",
            )
        )


class LimpiarMovimientosSinMovimientosError(LimpiarMovimientosError):

    def __init__(self):
        super().__init__(
            detail=_detail(
                "LIMPMOV_004",
                "La empresa no tiene movimientos de prueba que se puedan limpiar.",
                "No es necesario ejecutar la limpieza: los documentos enviados a la DIAN "
                "y los saldos iniciales se conservan automáticamente.",
            )
        )


class LimpiarMovimientosEjecucionError(LimpiarMovimientosError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(self, mensaje: str | None = None, solucion: str | None = None):
        super().__init__(
            detail=_detail(
                "LIMPMOV_005",
                mensaje
                or (
                    "No se pudo completar la limpieza de movimientos. "
                    "Intente nuevamente o contacte a soporte."
                ),
                solucion
                or (
                    "Verifique que la empresa esté activa y que su base de datos esté disponible. "
                    "Si el problema continúa, comuníquese con el equipo de Oceanic."
                ),
            )
        )
