"""
Errores personalizados para el modelo Grupo.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class GrupoError(APIException):
    """Clase base para errores de Grupo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en grupo"
    default_code = "grupo_error"


class GrupoPermissionError(GrupoError):
    """Error de permisos para grupo."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a grupos"
    default_code = "grupo_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a grupos",
                "errors": [
                    {
                        "code": "GRUPO_001",
                        "message": "No tiene permiso para acceder a grupos",
                        "solution": "Comunicarse con el administrador y solicitar acceso a grupos",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoAlreadyExistsError(GrupoError):
    """Error cuando el grupo ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Grupo ya existente"
    default_code = "grupo_already_exists"

    def __init__(self, descripcion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Grupo ya existente",
                "errors": [
                    {
                        "code": "GRUPO_002",
                        "message": (
                            f"Ya existe grupo {descripcion}"
                            if descripcion
                            else "Ya existe grupo"
                        ),
                        "solution": "Verificar que el grupo no exista previamente",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoRequiredFieldError(GrupoError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "grupo_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "GRUPO_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {field_name}"
                            if campo
                            else "Proporcione un valor válido para el campo descripcion"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoCreateError(GrupoError):
    """Error al crear grupo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear grupo"
    default_code = "grupo_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "grupo"
            detail = {
                "message": "Error al crear grupo",
                "errors": [
                    {
                        "code": "GRUPO_003",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verificar Grupo no se haya eliminado. Recargar datos.",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoUpdateError(GrupoError):
    """Error al modificar grupo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar grupo"
    default_code = "grupo_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "grupo"
            detail = {
                "message": "Error al modificar grupo",
                "errors": [
                    {
                        "code": "GRUPO_005",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verificar Grupo no se haya eliminado. Recargar datos.",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoNotFoundError(GrupoError):
    """Error cuando el grupo no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló grupo"
    default_code = "grupo_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló grupo",
                "errors": [
                    {
                        "code": "GRUPO_003",
                        "message": "No existe grupo",
                        "solution": "Verificar grupo no se haya eliminado. Recargar datos.",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoDeleteError(GrupoError):
    """Error al eliminar grupo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar grupo"
    default_code = "grupo_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "grupo"
            detail = {
                "message": "Error al eliminar grupo",
                "errors": [
                    {
                        "code": "GRUPO_006",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoInUseError(GrupoError):
    """Error cuando el grupo está siendo usado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Grupo está siendo usado, no se permite eliminar"
    default_code = "grupo_in_use"

    _MENSAJES = {
        "subgrupos": "El grupo tiene subgrupos asociados",
        "productos": "El grupo tiene productos asociados",
        "subgrupos_y_productos": (
            "El grupo tiene subgrupos y productos asociados"
        ),
    }
    _SOLUCIONES = {
        "subgrupos": (
            "Elimine o reasigne los subgrupos antes de eliminar el grupo."
        ),
        "productos": (
            "Reasigne los productos a otro grupo antes de eliminarlo."
        ),
        "subgrupos_y_productos": (
            "Elimine o reasigne subgrupos y productos antes de eliminar "
            "el grupo."
        ),
    }

    def __init__(self, motivo="subgrupos_y_productos", detail=None, code=None):
        if detail is None:
            mensaje = self._MENSAJES.get(
                motivo, self._MENSAJES["subgrupos_y_productos"]
            )
            solucion = self._SOLUCIONES.get(
                motivo, self._SOLUCIONES["subgrupos_y_productos"]
            )
            detail = {
                "message": "Grupo está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "GRUPO_005",
                        "message": mensaje,
                        "solution": solucion,
                        "field": "grupo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoInactivoError(GrupoError):
    """Error cuando el grupo está inactivo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Grupo inactivo"
    default_code = "grupo_inactivo"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Grupo inactivo",
                "errors": [
                    {
                        "code": "GRUPO_007",
                        "message": "El grupo debe estar activo",
                        "solution": "Seleccionar un grupo activo para asociar a la sección KDS",
                        "field": "grupos_adicionados",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
