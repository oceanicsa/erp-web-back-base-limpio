"""
Errores personalizados para DocumentosAdjuntos
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class AdjuntoError(APIException):
    """Clase base para errores de Adjunto"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en operación de Adjunto"
    default_code = "adjunto_error"


class AdjuntoPermissionError(AdjuntoError):
    """Error cuando el usuario no tiene permisos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a adjuntos"
    default_code = "adjunto_permission_error"

    def __init__(self, action="read", detail=None, code=None):
        if detail is None:
            action_map = {
                "create": "registrar",
                "update": "modificar",
                "read": "acceder",
                "delete": "eliminar",
            }
            action_text = action_map.get(action, "acceder")

            detail = {
                "message": f"No tiene permiso para {action_text} adjuntos a documentos",
                "errors": [
                    {
                        "code": "DOCINV_001",
                        "message": f"No tiene permiso para {action_text} adjuntos a documentos.",
                        "solution": "Comunicarse con el administrador y solicitar permiso para modificar documentos de inventarios.",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class AdjuntoNotFoundError(AdjuntoError):
    """Error cuando no se encuentra el adjunto"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló el adjunto"
    default_code = "adjunto_not_found"

    def __init__(
        self, adjunto_id=None, titulo=None, documento=None, detail=None, code=None
    ):
        if detail is None:
            if titulo and documento:
                mensaje = f"No existe el adjunto {titulo} del documento {documento}."
            elif adjunto_id:
                mensaje = f"No existe el adjunto con ID {adjunto_id}."
            else:
                mensaje = "No existe el adjunto."

            detail = {
                "message": "No se halló el adjunto",
                "errors": [
                    {
                        "code": "ADJINV_003",
                        "message": mensaje,
                        "solution": "Verificar el adjunto o el documento no se haya eliminado. Recargar datos.",
                        "field": "adjunto",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class AdjuntoInvalidError(AdjuntoError):
    """Error cuando el adjunto no es válido (peso máximo, formato, etc.)"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Adjunto no válido"
    default_code = "adjunto_invalid"

    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            mensaje_default = mensaje or "El peso máximo debe ser de 10 MB."
            detail = {
                "message": "Adjunto no válido",
                "errors": [
                    {
                        "code": "ADJINV_006",
                        "message": mensaje_default,
                        "solution": "Verifique el tamaño y formato del archivo e intente nuevamente.",
                        "field": "archivo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class AdjuntoRequiredFieldError(AdjuntoError):
    """Error cuando falta un campo requerido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "adjunto_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_text = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "ADJINV_007",
                        "message": f"El campo {campo_text} es requerido",
                        "solution": f"Proporcione el valor para {campo_text}",
                        "field": campo_text,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
