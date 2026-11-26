"""
Errores personalizados para el modelo Subgrupo
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class SubgrupoError(APIException):
    """Error base para Subgrupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en subgrupo"
    default_code = "subgrupo_error"


class SubgrupoPermissionError(SubgrupoError):
    """Error de permisos para Subgrupo"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a subgrupos"
    default_code = "SUBGRP_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a subgrupos de productos",
                "errors": [
                    {
                        "code": "SUBGRP_001",
                        "message": "No tiene permiso para acceder a subgrupos de productos",
                        "solution": "Comunicarse con el administrador y solicitar acceso a subgrupos de productos",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoAlreadyExistsError(SubgrupoError):
    """Error cuando ya existe un subgrupo con la misma descripción en el mismo grupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Subgrupo ya existente"
    default_code = "SUBGRP_002"

    def __init__(self, descripcion=None, grupo=None, detail=None, code=None):
        if descripcion and grupo:
            message = (
                f"Ya existe subgrupo de producto {descripcion} para el grupo {grupo}"
            )
        else:
            message = f"Ya existe subgrupo de producto"
        if detail is None:
            detail = {
                "message": "Subgrupo de producto ya existente",
                "errors": [
                    {
                        "code": "SUBGRP_002",
                        "message": message,
                        "solution": "Verificar ya existe el subgrupo para el grupo",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoNotFoundError(SubgrupoError):
    """Error cuando no se encuentra un subgrupo"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló subgrupo"
    default_code = "SUBGRP_003"

    def __init__(self, subgrupo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló subgrupo de productos",
                "errors": [
                    {
                        "code": "SUBGRP_003",
                        "message": "No existe subgrupo de productos",
                        "solution": "Verificar subgrupo de productos no se haya eliminado. Recargar datos.",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoRequiredFieldError(SubgrupoError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "SUBGRP_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "SUBGRP_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {campo}"
                            if campo
                            else "Proporcione un valor válido para el campo"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoCreateError(SubgrupoError):
    """Error al crear subgrupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear subgrupo"
    default_code = "SUBGRP_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear Subgrupo",
                "errors": [
                    {
                        "code": "SUBGRP_005",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoUpdateError(SubgrupoError):
    """Error al actualizar subgrupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar subgrupo"
    default_code = "SUBGRP_006"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar subgrupo de productos",
                "errors": [
                    {
                        "code": "SUBGRP_006",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoDeleteError(SubgrupoError):
    """Error al eliminar subgrupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar subgrupo"
    default_code = "SUBGRP_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar Subgrupo",
                "errors": [
                    {
                        "code": "SUBGRP_007",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoInUseError(SubgrupoError):
    """Error cuando el subgrupo está siendo usado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Subgrupo está siendo usado, no se permite eliminar"
    default_code = "SUBGRP_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Subgrupo está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "SUBGRP_005",
                        "message": "Subgrupo está siendo usado",
                        "solution": "Consultar los productos. No pueden estar asociados a producto para eliminarlo",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoValidationError(SubgrupoError):
    """Error de validación para subgrupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en subgrupo"
    default_code = "SUBGRUPO_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación en subgrupo",
                "errors": [
                    {
                        "code": "SUBGRP_009",
                        "message": "Error de validación en subgrupo",
                        "solution": "Verificar los datos enviados",
                        "field": "subgrupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SubgrupoDuplicateDescriptionError(SubgrupoError):
    """Error cuando ya existe un subgrupo con la misma descripción en el mismo grupo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Ya existe un subgrupo con esta descripción en el mismo grupo"
    default_code = "SUBGRUPO_010"

    def __init__(self, descripcion=None, grupo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Ya existe un subgrupo con esta descripción en el mismo grupo",
                "errors": [
                    {
                        "code": "SUBGRP_010",
                        "message": "Ya existe subgrupo con esta descripción",
                        "solution": "Verificar ya existe el subgrupo para el grupo",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
