"""
Errores personalizados para el modelo Resolucion
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class ResolucionesError(APIException):
    """Error base para Resolucion"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en resolución"
    default_code = "resoluciones_error"


class ResolucionesPermissionError(ResolucionesError):
    """Error de permisos para Resolucion"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a resoluciones"
    default_code = "RESFAC_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a resoluciones",
                "errors": [
                    {
                        "code": "RESFAC_001",
                        "message": "No tiene permiso para acceder resoluciones",
                        "solution": "Comunicarse con el administrador y solicitar acceso a resoluciones",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesAlreadyExistsError(ResolucionesError):
    """Error cuando ya existe una resolución con el mismo número"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Resolución ya existente"
    default_code = "RESFAC_002"

    def __init__(self, numero_resolucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Resolución ya existente",
                "errors": [
                    {
                        "code": "RESFAC_002",
                        "message": f"Ya existe resolución con este número: {numero_resolucion}",
                        "solution": "Verificar número de resolución",
                        "field": "numero_resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesNotFoundError(ResolucionesError):
    """Error cuando no se encuentra una resolución"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló resolución"
    default_code = "RESFAC_003"

    def __init__(self, resolucion_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló resolución",
                "errors": [
                    {
                        "code": "RESFAC_003",
                        "message": "No existe resolución",
                        "solution": "Verificar que el registro no se haya eliminado. Recargar datos.",
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesRequiredFieldError(ResolucionesError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "RESFAC_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "RESFAC_004",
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


class ResolucionesCreateError(ResolucionesError):
    """Error al crear resolución"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear resolución"
    default_code = "RESFAC_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear resolución",
                "errors": [
                    {
                        "code": "RESFAC_007",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesUpdateError(ResolucionesError):
    """Error al actualizar resolución"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar resolución"
    default_code = "RESFAC_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar resolución",
                "errors": [
                    {
                        "code": "RESFAC_008",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesDeleteError(ResolucionesError):
    """Error al eliminar resolución"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar resolución"
    default_code = "RESFAC_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar resolución",
                "errors": [
                    {
                        "code": "RESFAC_009",
                        "message": "mensaje de error",
                        "solution": "información para solucionar",
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesInUseError(ResolucionesError):
    """Error cuando la resolución está siendo usada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Resolución está siendo usada, no se permite eliminar"
    default_code = "RESFAC_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Resolución está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "RESFAC_005",
                        "message": "Resolución está siendo usada",
                        "solution": "Consultar los documentos. No pueden estar asociados a documentos para eliminarlos",
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ResolucionesValidationError(ResolucionesError):
    """Error de validación para resolución"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en resolución"
    default_code = "RESFAC_006"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error de validación en resolución"
            solucion_final = solucion or "Verificar los datos enviados"

            detail = {
                "message": mensaje_final,
                "errors": [
                    {
                        "code": "RESFAC_006",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": "resolucion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
