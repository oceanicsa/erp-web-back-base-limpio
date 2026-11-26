from rest_framework.exceptions import APIException


class AccionInvalidaError(APIException):
    """Error cuando se pasa una acción inválida a validate_permissions"""

    status_code = 400
    default_detail = "Error en la acción especificada"
    default_code = "ACCION_INVALIDA"

    def __init__(self, accion):
        self.accion = accion
        detail = {
            "message": "Error en la acción especificada",
            "errors": [
                {
                    "code": "ACCION_INVALIDA_001",
                    "message": f"La acción '{accion}' no es válida.",
                    "solution": "Verifique la acción e intente nuevamente contactando al administrador del sistema",
                    "field": "accion",
                }
            ],
        }
        super().__init__(detail)
