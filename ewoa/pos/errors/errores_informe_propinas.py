"""Errores personalizados para informe de propinas POS."""

from rest_framework import status
from rest_framework.exceptions import APIException


class InformePropinasError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en informe de propinas"
    default_code = "informe_propinas_error"


class InformePropinasValidationError(InformePropinasError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Parámetros de consulta inválidos"
    default_code = "informe_propinas_validation"

    def __init__(
        self,
        *,
        mensaje: str,
        solucion: str,
        campo: str,
        error_code: str = "POSPRO_001",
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
