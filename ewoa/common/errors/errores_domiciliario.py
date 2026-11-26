"""Errores personalizados para el modelo Domiciliario."""

from rest_framework import status
from rest_framework.exceptions import APIException


class DomiciliarioError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en domiciliario"
    default_code = "domiciliario_error"


class DomiciliarioPermissionError(DomiciliarioError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a domiciliarios"
    default_code = "domiciliario_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a domiciliarios",
                "errors": [
                    {
                        "code": "DOMIC_001",
                        "message": "No tiene permiso para acceder a domiciliarios",
                        "solution": "Solicite el permiso al administrador",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioAlreadyExistsError(DomiciliarioError):
    def __init__(self, nombre=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Domiciliario ya existente",
                "errors": [
                    {
                        "code": "DOMIC_002",
                        "message": f"Ya existe un domiciliario con el nombre '{nombre}'.",
                        "solution": "Use otro nombre",
                        "field": "nombre",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioRequiredFieldError(DomiciliarioError):
    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Campo requerido",
                "errors": [
                    {
                        "code": "DOMIC_003",
                        "message": f"El campo '{campo}' es obligatorio.",
                        "solution": "Complete el campo e intente de nuevo",
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioNotFoundError(DomiciliarioError):
    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self, domiciliario_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Domiciliario no encontrado",
                "errors": [
                    {
                        "code": "DOMIC_004",
                        "message": f"No existe el domiciliario id={domiciliario_id}.",
                        "solution": "Verifique el identificador",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioValidationError(DomiciliarioError):
    def __init__(self, errors=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Datos de domiciliario inválidos",
                "errors": errors or [],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioCreateError(DomiciliarioError):
    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se pudo crear el domiciliario",
                "errors": [
                    {
                        "code": "DOMIC_005",
                        "message": str(mensaje or "Error al crear"),
                        "solution": "Verifique los datos e intente de nuevo",
                        "field": None,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioUpdateError(DomiciliarioError):
    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se pudo actualizar el domiciliario",
                "errors": [
                    {
                        "code": "DOMIC_006",
                        "message": str(mensaje or "Error al actualizar"),
                        "solution": "Verifique los datos e intente de nuevo",
                        "field": None,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioDeleteError(DomiciliarioError):
    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se pudo eliminar el domiciliario",
                "errors": [
                    {
                        "code": "DOMIC_007",
                        "message": str(mensaje or "Error al eliminar"),
                        "solution": "Verifique e intente de nuevo",
                        "field": None,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioInUseError(DomiciliarioError):
    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Domiciliario en uso",
                "errors": [
                    {
                        "code": "DOMIC_008",
                        "message": "El domiciliario está asociado a documentos y no puede eliminarse.",
                        "solution": "Inactívelo en lugar de eliminarlo",
                        "field": None,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DomiciliarioInactiveError(DomiciliarioError):
    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Domiciliario inactivo",
                "errors": [
                    {
                        "code": "DOMIC_009",
                        "message": "El domiciliario seleccionado está inactivo.",
                        "solution": "Elija un domiciliario activo",
                        "field": "domiciliario_id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
