"""Errores personalizados para informe ventas por forma de pago."""

from rest_framework import status
from rest_framework.exceptions import APIException


class InformeVentasFormaPagoError(APIException):
    """Clase base de errores del informe ventas por forma de pago."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en informe de ventas por forma de pago"
    default_code = "informe_ventas_forma_pago_error"


class InformeVentasFormaPagoValidationError(InformeVentasFormaPagoError):
    """Error de validación de parámetros para el informe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Parámetros de consulta inválidos"
    default_code = "informe_ventas_forma_pago_validation"

    def __init__(
        self,
        *,
        mensaje: str,
        solucion: str,
        campo: str,
        error_code: str = "POSIFP_001",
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
