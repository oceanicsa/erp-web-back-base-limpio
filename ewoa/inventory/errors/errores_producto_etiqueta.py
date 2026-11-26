"""
Errores específicos para ProductoEtiqueta
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class ProductoEtiquetaError(APIException):
    """Clase base para errores de ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en etiqueta de producto"
    default_code = "producto_etiqueta_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if mensaje:
            detail = mensaje
        if solucion:
            # Agregar la solución al detalle si se proporciona
            if detail:
                detail = f"{detail}. {solucion}"
            else:
                detail = solucion
        super().__init__(detail=detail, code=code)


class ProductoEtiquetaPermissionError(ProductoEtiquetaError):
    """Error de permisos para ProductoEtiqueta"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permisos para realizar esta acción"
    default_code = "PET_001"


class ProductoEtiquetaRequiredFieldError(ProductoEtiquetaError):
    """Error de campo requerido para ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Campo requerido faltante"
    default_code = "PET_002"


class ProductoEtiquetaAlreadyExistsError(ProductoEtiquetaError):
    """Error cuando ya existe una ProductoEtiqueta"""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Ya existe una etiqueta con este nombre"
    default_code = "PET_003"


class ProductoEtiquetaNotFoundError(ProductoEtiquetaError):
    """Error cuando no se encuentra una ProductoEtiqueta"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se encontró la etiqueta"
    default_code = "PET_004"


class ProductoEtiquetaValidationError(ProductoEtiquetaError):
    """Error de validación para ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación"
    default_code = "PET_005"


class ProductoEtiquetaCreateError(ProductoEtiquetaError):
    """Error al crear ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear etiqueta"
    default_code = "PET_006"


class ProductoEtiquetaUpdateError(ProductoEtiquetaError):
    """Error al actualizar ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al actualizar etiqueta"
    default_code = "PET_007"


class ProductoEtiquetaDeleteError(ProductoEtiquetaError):
    """Error al eliminar ProductoEtiqueta"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar etiqueta"
    default_code = "PET_008"


class ProductoEtiquetaInUseError(ProductoEtiquetaError):
    """Error cuando la etiqueta está en uso"""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "La etiqueta está siendo utilizada por uno o más productos"
    default_code = "PET_009"
