"""
Errores personalizados para el modelo Vendedor.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class VendedorError(APIException):
    """Clase base para errores de Vendedor."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en vendedor"
    default_code = "vendedor_error"


class VendedorPermissionError(VendedorError):
    """Error de permisos para vendedor."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a vendedores"
    default_code = "vendedor_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a vendedores",
                "errors": [
                    {
                        "code": "VEN_001",
                        "message": "No tiene permiso para acceder vendedores",
                        "solution": "Comunicarse con el administrador y solicitar acceso a vendedores",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorAlreadyExistsError(VendedorError):
    """Error cuando el vendedor ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Vendedor ya existente"
    default_code = "vendedor_already_exists"

    def __init__(self, nombre=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Vendedor ya existente",
                "errors": [
                    {
                        "code": "VEN_002",
                        "message": (
                            f"Ya existe vendedor {nombre}"
                            if nombre
                            else "Ya existe vendedor"
                        ),
                        "solution": "Verificar que el vendedor no exista previamente",
                        "field": "nombre",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorRequiredFieldError(VendedorError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "vendedor_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "VEN_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {field_name}"
                            if campo
                            else "Proporcione un valor válido para el campo requerido"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorCreateError(VendedorError):
    """Error al crear vendedor."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear vendedor"
    default_code = "vendedor_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "vendedor"
            detail = {
                "message": "Error al crear vendedor",
                "errors": [
                    {
                        "code": "VEN_005",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verificar vendedor no se haya eliminado. Recargar datos.",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorUpdateError(VendedorError):
    """Error al modificar vendedor."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar vendedor"
    default_code = "vendedor_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "vendedor"
            detail = {
                "message": "Error al modificar vendedor",
                "errors": [
                    {
                        "code": "VEN_006",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verificar vendedor no se haya eliminado. Recargar datos.",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorNotFoundError(VendedorError):
    """Error cuando el vendedor no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló vendedor"
    default_code = "vendedor_not_found"

    def __init__(self, vendedor=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló vendedor",
                "errors": [
                    {
                        "code": "VEN_003",
                        "message": (
                            f"Vendedor con ID {vendedor} no encontrado"
                            if vendedor
                            else "No existe vendedor"
                        ),
                        "solution": "Verificar vendedor no se haya eliminado. Recargar datos.",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorDeleteError(VendedorError):
    """Error al eliminar vendedor."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar vendedor"
    default_code = "vendedor_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "vendedor"
            detail = {
                "message": "Error al eliminar vendedor",
                "errors": [
                    {
                        "code": "VEN_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorInUseError(VendedorError):
    """Error cuando el vendedor está siendo usado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Vendedor está siendo usado, no se permite eliminar"
    default_code = "vendedor_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Vendedor está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "VEN_005",
                        "message": "Vendedor está siendo usado",
                        "solution": "Consultar los terceros o documentos. No pueden estar asociados a terceros o documentos para eliminarlo",
                        "field": "vendedor",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorValidationError(VendedorError):
    """Error de validación general del vendedor."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación"
    default_code = "vendedor_validation"

    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación",
                "errors": [
                    {
                        "code": "VEN_009",
                        "message": mensaje
                        or "Error de validación en los datos del vendedor",
                        "solution": "Verificar los datos enviados",
                        "field": "vendedor",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VendedorInactiveError(VendedorError):
    """Error cuando el vendedor está inactivo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El vendedor debe estar activo"
    default_code = "VEN_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El vendedor debe estar activo",
                "errors": [
                    {
                        "code": "VEN_007",
                        "message": "El vendedor debe estar activo",
                        "solution": "Verificar que el vendedor esté activo",
                        "field": "vendedor",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
