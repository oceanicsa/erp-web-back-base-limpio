"""Errores reutilizables para catálogos y consecutivos CxC."""

from rest_framework import status
from rest_framework.exceptions import APIException


class CxcCatalogoError(APIException):
    """Error API uniforme para módulos CxC."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CXC_000"
    default_detail = "Error de validación CxC"

    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str,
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
