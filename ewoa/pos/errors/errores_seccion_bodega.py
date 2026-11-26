"""
Errores personalizados para el modelo PosSeccionBodega.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosSeccionBodegaError(APIException):
    """Clase base para errores de sección POS (bodega)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en sección bodega POS"
    default_code = "SECBOD_000"


class PosSeccionBodegaPermissionError(PosSeccionBodegaError):
    """Error de permisos para sección bodega."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a secciones de bodega POS"
    default_code = "SECBOD_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a secciones de bodega POS",
                "errors": [
                    {
                        "code": "SECBOD_001",
                        "message": "No tiene permiso para acceder a secciones de bodega POS",
                        "solution": "Comunicarse con el administrador y solicitar acceso a secciones de bodega POS",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaRequiredFieldError(PosSeccionBodegaError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "SECBOD_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "bodega"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "SECBOD_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {field_name}",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaDatoInvalidoError(PosSeccionBodegaError):
    """Error cuando los datos no son válidos (ej. capacidad negativa)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "SECBOD_006"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "general"
            detail = {
                "message": "Datos no válidos",
                "errors": [
                    {
                        "code": "SECBOD_006",
                        "message": "Verifique los datos enviados",
                        "solution": "Verifique los datos e intente nuevamente",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaNotFoundError(PosSeccionBodegaError):
    """Error cuando la sección no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló sección de bodega POS"
    default_code = "SECBOD_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló sección de bodega POS",
                "errors": [
                    {
                        "code": "SECBOD_003",
                        "message": "No existe la sección",
                        "solution": "Verificar que la sección no se haya eliminado. Recargar datos.",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaDescripcionDuplicadaError(PosSeccionBodegaError):
    """Error cuando existe otra sección con la misma descripción en la misma bodega."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Sección ya existente"
    default_code = "SECBOD_002"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Sección ya existente",
                "errors": [
                    {
                        "code": "SECBOD_002",
                        "message": "Ya existe una sección con la misma descripción en esta bodega",
                        "solution": "Use una descripción diferente o verifique las secciones existentes",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaEnUsoError(PosSeccionBodegaError):
    """Error cuando se intenta eliminar una sección que tiene mesas asociadas."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La sección está siendo usada"
    default_code = "SECBOD_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La sección está siendo usada",
                "errors": [
                    {
                        "code": "SECBOD_005",
                        "message": "No se puede eliminar la sección porque tiene mesas asociadas",
                        "solution": "Eliminar o reasignar las mesas asociadas antes de eliminar la sección",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionBodegaBodegaInactivaError(PosSeccionBodegaError):
    """Error cuando la bodega está inactiva (usa código BOD_007)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Bodega inactiva"
    default_code = "BOD_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Bodega inactiva",
                "errors": [
                    {
                        "code": "BOD_007",
                        "message": "La bodega no está activa",
                        "solution": "Verifique el estado de la bodega e intente nuevamente",
                        "field": "bodega",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
