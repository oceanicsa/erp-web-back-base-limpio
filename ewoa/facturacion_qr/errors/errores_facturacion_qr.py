"""Errores API tienda virtual / catálogo QR."""

from rest_framework import status
from rest_framework.exceptions import APIException


class FacturacionQrError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en tienda virtual"
    default_code = "FQR_000"


class FacturacionQrPermissionError(FacturacionQrError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "FQR_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para configurar la tienda virtual",
                "errors": [
                    {
                        "code": "FQR_001",
                        "message": "Permiso denegado",
                        "solution": "Solicite permisos al administrador",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FacturacionQrValidationError(FacturacionQrError):
    default_code = "FQR_002"


class FacturacionQrTipoDocumentoError(FacturacionQrValidationError):
    def __init__(self, *, message: str, solution: str):
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": "FQR_003",
                        "message": message,
                        "solution": solution,
                        "field": "tipo_documento",
                    }
                ],
            }
        )


class FacturacionQrModoTiendaError(FacturacionQrValidationError):
    def __init__(self, *, message: str, solution: str, field: str = "modo"):
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": "FQR_004",
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            }
        )


class FacturacionQrNotPublishedError(FacturacionQrError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "FQR_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La tienda virtual no está publicada",
                "errors": [
                    {
                        "code": "FQR_005",
                        "message": "Active catálogo o tienda virtual antes de compartir",
                        "solution": "Guarde la configuración con un modo distinto a desactivado",
                        "field": "modo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
