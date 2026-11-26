"""Errores uniformes para el módulo CxP."""

from rest_framework import status
from rest_framework.exceptions import APIException


class CxpError(APIException):
    """Error API para validaciones y reglas CxP."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CXP_000"
    default_detail = "Error de validación CxP"

    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str = "Revise la información enviada.",
        field: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.status_code = status_code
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
            },
            code=code,
        )
