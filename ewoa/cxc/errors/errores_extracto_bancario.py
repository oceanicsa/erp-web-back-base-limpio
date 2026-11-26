"""Errores API para extracto bancario CxC."""

from rest_framework import status
from rest_framework.exceptions import APIException


class ExtractoBancarioCxcError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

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


class ExtractoBancarioLimiteEjecucionesError(APIException):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS

    def __init__(self, *, consumo: int, limite: int):
        super().__init__(
            detail={
                "message": (
                    f"Ha alcanzado el límite mensual de {limite} lecturas OCR "
                    f"(facturas de compra + extractos bancarios). Lleva {consumo} este mes."
                ),
                "errors": [
                    {
                        "code": "CXC_EXT_429",
                        "message": "Cupo mensual OCR compartido agotado.",
                        "solution": (
                            "Espere al próximo mes o solicite al administrador aumentar "
                            "factura_ocr_limite_mensual."
                        ),
                        "field": "factura_ocr_limite_mensual",
                    }
                ],
                "data": {"consumo": consumo, "limite": limite},
            }
        )


class ExtractoBancarioArchivoError(APIException):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY

    def __init__(self, *, message: str, solution: str = ""):
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": "CXC_EXT_422",
                        "message": message,
                        "solution": solution
                        or "Verifique el formato del archivo e intente de nuevo.",
                        "field": "archivo",
                    }
                ],
            }
        )
