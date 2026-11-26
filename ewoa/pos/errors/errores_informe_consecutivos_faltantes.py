"""Errores de validación del informe POS de consecutivos faltantes (tirilla PDF)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class InformeConsecutivosFaltantesError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en informe de consecutivos faltantes"
    default_code = "informe_consecutivos_faltantes_error"


class InformeConsecutivosFaltantesValidationError(InformeConsecutivosFaltantesError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Parámetros de consulta inválidos"
    default_code = "informe_consecutivos_faltantes_validation"

    def __init__(
        self,
        *,
        mensaje: str,
        solucion: str,
        campo: str,
        error_code: str = "POSCON_001",
        detail=None,
        code=None,
    ):
        if detail is None:
            detail = {
                "message": "Parámetros de consulta inválidos",
                "errors": [
                    {
                        "code": error_code,
                        "message": mensaje,
                        "solution": solucion,
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
