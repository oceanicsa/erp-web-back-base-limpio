"""
Excepciones personalizadas para manejo de consecutivos de documentos.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class ConsecutivoError(APIException):
    """Excepción base para errores de consecutivos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CONSEC_001"
    default_detail = {
        "message": "Error al gestionar consecutivo",
        "errors": [
            {
                "code": "CONSEC_001",
                "message": "Error al gestionar el consecutivo del documento",
                "solution": "Verificar la configuración de consecutivos. Contactar al administrador.",
                "field": "consecutivo",
            }
        ],
    }


class ConsecutivoNoExisteError(APIException):
    """Excepción cuando no existe consecutivo configurado"""

    status_code = status.HTTP_404_NOT_FOUND
    default_code = "CONSEC_002"
    default_detail = {
        "message": "Consecutivo no configurado",
        "errors": [
            {
                "code": "CONSEC_002",
                "message": "No existe consecutivo configurado para el tipo de documento y bodega especificados",
                "solution": "Configurar consecutivo en el módulo de tipo de documento.",
                "field": "consecutivo",
            }
        ],
    }


class ConsecutivoFueraDeRangoError(APIException):
    """Excepción cuando el consecutivo está fuera del rango de la resolución"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CONSEC_003"
    default_detail = {
        "message": "Consecutivo fuera de rango",
        "errors": [
            {
                "code": "CONSEC_003",
                "message": "El consecutivo está fuera del rango permitido por la resolución de facturación",
                "solution": "Verificar rango de resolución. Contactar al administrador.",
                "field": "consecutivo",
            }
        ],
    }


class ConsecutivoResolucionVencidaError(APIException):
    """Excepción cuando la resolución de facturación está vencida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CONSEC_004"
    default_detail = {
        "message": "Resolución de facturación vencida",
        "errors": [
            {
                "code": "CONSEC_004",
                "message": "La resolución de facturación no está vigente para la fecha del documento",
                "solution": "Verificar fecha del documento o registrar nueva resolución.",
                "field": "consecutivo",
            }
        ],
    }


class ConsecutivoCreateError(APIException):
    """Excepción al crear o actualizar consecutivo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CONSEC_005"

    def __init__(self, mensaje: str = None, solucion: str = None):
        detail = {
            "message": "Error al gestionar consecutivo",
            "errors": [
                {
                    "code": self.default_code,
                    "message": mensaje or "Error al crear o actualizar el consecutivo",
                    "solution": solucion
                    or "Verificar datos del consecutivo. Contactar al administrador.",
                    "field": "consecutivo",
                }
            ],
        }
        super().__init__(detail)


class ConsecutivoBloqueoError(APIException):
    """Excepción cuando no se puede bloquear el consecutivo para actualizar"""

    status_code = status.HTTP_409_CONFLICT
    default_code = "CONSEC_006"
    default_detail = {
        "message": "Error al bloquear consecutivo",
        "errors": [
            {
                "code": "CONSEC_006",
                "message": "No se pudo bloquear el consecutivo para actualización",
                "solution": "Intentar nuevamente. Si persiste, contactar al administrador.",
                "field": "consecutivo",
            }
        ],
    }
