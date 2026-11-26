"""
Errores para tokens QR de mesas.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class QrTableTokenError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en token QR"
    default_code = "QRTOK_000"


class QrTableTokenPermissionError(QrTableTokenError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para gestionar tokens QR"
    default_code = "QRTOK_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para gestionar tokens QR",
                "errors": [
                    {
                        "code": "QRTOK_001",
                        "message": "Permiso denegado",
                        "solution": "Solicite permisos de tokens QR al administrador",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrTableTokenRequiredFieldError(QrTableTokenError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "QRTOK_002"

    def __init__(self, campo: str, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "QRTOK_002",
                        "message": f"El campo {campo} es obligatorio",
                        "solution": f"Proporcione un valor válido para {campo}",
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrTableTokenNotFoundError(QrTableTokenError):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Menú de mesa no disponible"
    default_code = "QRTOK_003"

    def __init__(self, detail=None, code=None, *, public: bool = False):
        if detail is None:
            if public:
                detail = {
                    "message": "Menú de mesa no disponible",
                    "errors": [
                        {
                            "code": "QRTOK_003",
                            "message": (
                                "No encontramos el menú de su mesa. "
                                "Use el código QR de la mesa o pida ayuda al mesero."
                            ),
                            "solution": (
                                "Escanee el código QR colocado en la mesa "
                                "o solicite uno nuevo al personal"
                            ),
                            "field": "mesa",
                        }
                    ],
                }
            else:
                detail = {
                    "message": "Token QR no válido",
                    "errors": [
                        {
                            "code": "QRTOK_003",
                            "message": "El token no existe o fue desactivado",
                            "solution": "Genere o regenere el QR desde gestión de mesas",
                            "field": "token",
                        }
                    ],
                }
        super().__init__(detail=detail, code=code)


class QrTableTokenMesaNotFoundError(QrTableTokenError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "QRTOK_004"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Mesa no encontrada",
                "errors": [
                    {
                        "code": "QRTOK_004",
                        "message": "La mesa indicada no existe",
                        "solution": "Verifique el identificador de la mesa",
                        "field": "mesa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrTableTokenMesaInactivaError(QrTableTokenError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "QRTOK_005"


class QrTableTokenAlreadyExistsError(QrTableTokenError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "QRTOK_006"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La mesa ya tiene un token QR activo",
                "errors": [
                    {
                        "code": "QRTOK_006",
                        "message": "Use regenerar para emitir un nuevo token",
                        "solution": "POST /api/qr/regenerate/ con el id de mesa",
                        "field": "mesa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrTableTokenNotConfiguredError(QrTableTokenError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "QRTOK_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La mesa no tiene token QR configurado",
                "errors": [
                    {
                        "code": "QRTOK_007",
                        "message": "Genere un token antes de regenerarlo",
                        "solution": "POST /api/qr/generate/",
                        "field": "mesa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
