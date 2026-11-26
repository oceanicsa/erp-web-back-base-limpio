"""
Errores personalizados para el modelo ConfiguracionGeneral
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class ConfiguracionGeneralError(APIException):
    """Error base para ConfiguracionGeneral"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en configuración general"
    default_code = "CONFIG_000"


class ConfiguracionGeneralIntegerOutOfRangeError(ConfiguracionGeneralError):
    """Error cuando el valor numérico excede el rango permitido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El valor numérico excede el rango permitido"
    default_code = "CONFIG_001"

    def __init__(self, configuracion=None, valor=None, detail=None, code=None):
        if detail is None:
            # Mensaje principal más amigable
            if configuracion:
                message = f"El valor numérico ingresado para '{configuracion}' es demasiado grande"
            else:
                message = "El valor numérico ingresado es demasiado grande"

            detail = {
                "message": message,
                "errors": [
                    {
                        "code": "CONFIG_001",
                        "message": "El número ingresado es demasiado grande. Por favor, ingrese un valor más pequeño",
                        "solution": "El valor máximo permitido es aproximadamente 2 mil millones. Por favor, verifique el número e intente nuevamente con un valor menor",
                        "field": "valor_numero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ConfiguracionGeneralValidationError(ConfiguracionGeneralError):
    """Error de validación para ConfiguracionGeneral"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en configuración general"
    default_code = "CONFIG_002"

    def __init__(self, message=None, field=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": message or "Error de validación en configuración general",
                "errors": [
                    {
                        "code": "CONFIG_002",
                        "message": message or "Error de validación",
                        "solution": "Verifique los datos proporcionados",
                        "field": field,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
