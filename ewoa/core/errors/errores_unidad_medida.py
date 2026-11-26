"""
Errores personalizados para el modelo UnidadDeMedida
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class UnidadMedidaError(APIException):
    """Error base para UnidadDeMedida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en unidad de medida"
    default_code = "unidad_medida_error"


class UnidadMedidaPermissionError(UnidadMedidaError):
    """Error de permisos para UnidadDeMedida"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a unidades de medida"
    default_code = "UNDMED_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a unidades de medida",
                "errors": [
                    {
                        "code": "UNDMED_001",
                        "message": "No tiene permiso para acceder a unidades de medida",
                        "solution": "Comunicarse con el administrador y solicitar acceso a unidades de medida",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaAlreadyExistsError(UnidadMedidaError):
    """Error cuando ya existe una unidad de medida con el mismo código o descripción"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Unidad de medida ya existente"
    default_code = "UNDMED_002"

    def __init__(self, codigo=None, descripcion=None, detail=None, code=None):
        if detail is None:
            if codigo:
                field_name = "codigo"
            elif descripcion:
                field_name = "descripcion"
            else:
                field_name = "campo"

            detail = {
                "message": "Unidad de medida ya existente",
                "errors": [
                    {
                        "code": "UNDMED_002",
                        "message": "Ya existe Unidad de Medida",
                        "solution": "Verificar",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaNotFoundError(UnidadMedidaError):
    """Error cuando no se encuentra una unidad de medida"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló unidad de medida"
    default_code = "UNDMED_003"

    def __init__(self, unidad_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló unidad de medida",
                "errors": [
                    {
                        "code": "UNDMED_003",
                        "message": "No existe unidad de medida",
                        "solution": "Verificar unidad de medida no se haya eliminado. Recargar datos.",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaRequiredFieldError(UnidadMedidaError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "UNDMED_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "UNDMED_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {campo_nombre}"
                            if campo
                            else "Proporcione un valor válido para el campo"
                        ),
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaCreateError(UnidadMedidaError):
    """Error al crear unidad de medida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear unidad de medida"
    default_code = "UNDMED_005"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear unidad de medida",
                "errors": [
                    {
                        "code": "UNDMED_005",
                        "message": mensaje or "Error al crear unidad de medida.",
                        "solution": solucion
                        or "Verificar datos de la unidad de medida. Recargar datos.",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaUpdateError(UnidadMedidaError):
    """Error al actualizar unidad de medida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar unidad de medida"
    default_code = "UNDMED_006"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar unidad de medida",
                "errors": [
                    {
                        "code": "UNDMED_006",
                        "message": mensaje or "Error al modificar unidad de medida.",
                        "solution": solucion
                        or "Verificar datos de la unidad de medida. Recargar datos.",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaDeleteError(UnidadMedidaError):
    """Error al eliminar unidad de medida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar unidad de medida"
    default_code = "UNDMED_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar unidad de medida",
                "errors": [
                    {
                        "code": "UNDMED_007",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaInUseError(UnidadMedidaError):
    """Error cuando la unidad de medida está siendo usada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Unidad de medida está siendo usada, no se permite eliminar"
    default_code = "UNDMED_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Unidad de medida está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "UNDMED_008",
                        "message": "Unidad de medida está siendo usada",
                        "solution": "Consultar los productos. No pueden estar asociados a producto para eliminarlo",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaValidationError(UnidadMedidaError):
    """Error de validación para unidad de medida"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en unidad de medida"
    default_code = "UNDMED_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación en unidad de medida",
                "errors": [
                    {
                        "code": "UNDMED_009",
                        "message": "Error de validación en unidad de medida",
                        "solution": "Verificar los datos enviados",
                        "field": "unidad_medida",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class UnidadMedidaDuplicateCodeError(UnidadMedidaError):
    """Error cuando ya existe una unidad de medida con el mismo código"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Ya existe una unidad de medida con este código"
    default_code = "UNDMED_010"

    def __init__(self, codigo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Ya existe una unidad de medida con este código",
                "errors": [
                    {
                        "code": "UNDMED_010",
                        "message": "Ya existe unidad de medida con este código",
                        "solution": "Verificar ya existe el código",
                        "field": "codigo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
