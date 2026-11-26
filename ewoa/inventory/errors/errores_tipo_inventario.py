"""
Errores personalizados para el modelo TipoInventario.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class TipoInventarioError(APIException):
    """Clase base para errores de TipoInventario."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en tipo de inventario"
    default_code = "tipo_inventario_error"


class TipoInventarioPermissionError(TipoInventarioError):
    """Error de permisos para tipo de inventario."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a tipos de inventario"
    default_code = "tipo_inventario_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a tipos de inventario",
                "errors": [
                    {
                        "code": "TIPINV_001",
                        "message": "No tiene permiso para acceder a tipos de inventario",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tipos de inventario",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioAlreadyExistsError(TipoInventarioError):
    """Error cuando el tipo de inventario ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de inventario ya existente"
    default_code = "tipo_inventario_already_exists"

    def __init__(self, descripcion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de inventario ya existente",
                "errors": [
                    {
                        "code": "TIPINV_002",
                        "message": "Ya existe tipo de inventario",
                        "solution": "Verificar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioRequiredFieldError(TipoInventarioError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "tipo_inventario_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TIPINV_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo_nombre}",
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioInactiveError(TipoInventarioError):
    """Error cuando el tipo de inventario está inactivo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de Inventario inactivo"
    default_code = "tipo_inventario_inactive"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de Inventario inactivo",
                "errors": [
                    {
                        "code": "TIPINV_007",
                        "message": "El tipo de inventario está inactivo.",
                        "solution": "Seleccione un tipo de inventario activo.",
                        "field": "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioCreateError(TipoInventarioError):
    """Error al crear tipo de inventario."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear tipo de inventario"
    default_code = "tipo_inventario_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear tipo de inventario",
                "errors": [
                    {
                        "code": "TIPINV_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioInactiveError(TipoInventarioError):
    """Error cuando el tipo de inventario está inactivo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de Inventario inactivo"
    default_code = "tipo_inventario_inactive"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo de Inventario inactivo",
                "errors": [
                    {
                        "code": "TIPINV_007",
                        "message": "Tipo de Inventario inactivo",
                        "solution": "Seleccione un tipo de inventario activo.",
                        "field": "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioUpdateError(TipoInventarioError):
    """Error al modificar tipo de inventario."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar tipo de inventario"
    default_code = "tipo_inventario_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar tipo de inventario",
                "errors": [
                    {
                        "code": "TIPINV_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioNotFoundError(TipoInventarioError):
    """Error cuando el tipo de inventario no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló tipo de inventario"
    default_code = "tipo_inventario_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló tipo de inventario",
                "errors": [
                    {
                        "code": "TIPINV_003",
                        "message": "No existe tipo de inventario",
                        "solution": "Verificar tipo de inventario no se haya eliminado. Recargar datos.",
                        "field": "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioDeleteError(TipoInventarioError):
    """Error al eliminar tipo de inventario."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar tipo de inventario"
    default_code = "tipo_inventario_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar tipo de inventario",
                "errors": [
                    {
                        "code": "TIPINV_009",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoInventarioInUseError(TipoInventarioError):
    """Error cuando el tipo de inventario está siendo usado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo de inventario está siendo usado, no se permite eliminar"
    default_code = "tipo_inventario_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El tipo de inventario está en uso y no puede eliminarse",
                "errors": [
                    {
                        "code": "TIPINV_005",
                        "message": "El tipo de inventario está en uso",
                        "solution": (
                            "Verifique que no tenga productos asociados ni "
                            "configuración contable definida."
                        ),
                        "field": "tipo_inventario",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
