"""Errores del informe analítico KDS (tiempos de preparación)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class InformeKdsDatosError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Parámetros del informe KDS inválidos."
    default_code = "KDSINF_006"

    def __init__(
        self,
        *,
        message: str = "Parámetros del informe KDS inválidos.",
        solution: str = "Revise los filtros del informe y vuelva a intentarlo.",
        field: str = "query_params",
        detail=None,
        code=None,
    ):
        if detail is None:
            detail = {
                "message": "No fue posible generar el informe KDS",
                "errors": [
                    {
                        "code": "KDSINF_006",
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
