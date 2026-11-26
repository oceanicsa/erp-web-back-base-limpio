"""
Errores personalizados para el modelo TipoTercero.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class TipoTerceroError(APIException):
    """Clase base para errores de TipoTercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en tipo de tercero"
    default_code = "tipo_tercero_error"


class TipoTerceroPermissionError(TipoTerceroError):
    """Error de permisos para tipo de tercero."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a tipos de tercero"
    default_code = "tipo_tercero_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a tipos de tercero",
                "errors": [
                    {
                        "code": "TIPTER_001",
                        "message": "No tiene permiso para acceder tipos de tercero",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tipos de tercero",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroAlreadyExistsError(TipoTerceroError):
    """Error cuando el tipo de tercero ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de tercero ya existente"
    default_code = "tipo_tercero_already_exists"

    def __init__(self, descripcion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de tercero ya existente",
                "errors": [
                    {
                        "code": "TIPTER_002",
                        "message": "Ya existe tipo de tercero",
                        "solution": "Verificar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroRequiredFieldError(TipoTerceroError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "tipo_tercero_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TIPTER_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {campo}"
                            if campo
                            else "Proporcione un valor válido para el campo descripcion"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroCreateError(TipoTerceroError):
    """Error al crear tipo de tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear tipo de tercero"
    default_code = "tipo_tercero_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear tipo de tercero",
                "errors": [
                    {
                        "code": "TIPTER_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroUpdateError(TipoTerceroError):
    """Error al modificar tipo de tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar tipo de tercero"
    default_code = "tipo_tercero_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar tipo de tercero",
                "errors": [
                    {
                        "code": "TIPTER_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroNotFoundError(TipoTerceroError):
    """Error cuando el tipo de tercero no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló tipo de tercero"
    default_code = "tipo_tercero_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló tipo de tercero",
                "errors": [
                    {
                        "code": "TIPTER_003",
                        "message": "No existe tipo de tercero",
                        "solution": "Verificar tipo de tercero no se haya eliminado. Recargar datos.",
                        "field": "tipo_tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroDeleteError(TipoTerceroError):
    """Error al eliminar tipo de tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar tipo de tercero"
    default_code = "tipo_tercero_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar tipo de tercero",
                "errors": [
                    {
                        "code": "TIPTER_009",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoTerceroInUseError(TipoTerceroError):
    """Error cuando el tipo de tercero está siendo usado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de tercero está siendo usado, no se permite eliminar"
    default_code = "tipo_tercero_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de tercero está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "TIPTER_005",
                        "message": "Tipo de tercero está siendo usado",
                        "solution": "Consultar los terceros. No pueden estar asociados a tercero para eliminarlo",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
