"""
Errores personalizados para el modelo PosSeccionMesa (Mesas POS).
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosSeccionMesaError(APIException):
    """Clase base para errores de sección mesa POS."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en mesa POS"
    default_code = "MESSEC_000"


class PosSeccionMesaPermissionError(PosSeccionMesaError):
    """Error de permisos para mesas POS."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a mesas POS"
    default_code = "MESSEC_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a mesas POS",
                "errors": [
                    {
                        "code": "MESSEC_001",
                        "message": "No tiene permiso para acceder a mesas POS",
                        "solution": "Comunicarse con el administrador y solicitar acceso a mesas POS",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaRequiredFieldError(PosSeccionMesaError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "MESSEC_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "MESSEC_004",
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


class PosSeccionMesaDatoInvalidoError(PosSeccionMesaError):
    """Error cuando los datos no son válidos (ej. capacidad negativa)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "MESSEC_006"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "general"
            detail = {
                "message": "Datos no válidos",
                "errors": [
                    {
                        "code": "MESSEC_006",
                        "message": "Verifique los datos enviados",
                        "solution": "Verifique los datos e intente nuevamente",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaDescripcionDuplicadaError(PosSeccionMesaError):
    """Error cuando existe duplicada la descripcion dentro de una misma sección."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Mesa duplicada"
    default_code = "MESSEC_002"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Mesa duplicada",
                "errors": [
                    {
                        "code": "MESSEC_002",
                        "message": "Ya existe una mesa con esa descripción en la sección",
                        "solution": "Use una descripción diferente o verifique las mesas existentes",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaNotFoundError(PosSeccionMesaError):
    """Error cuando la mesa no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló mesa POS"
    default_code = "MESSEC_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló mesa POS",
                "errors": [
                    {
                        "code": "MESSEC_003",
                        "message": "No existe la mesa",
                        "solution": "Verificar que la mesa no se haya eliminado. Recargar datos.",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaEnUsoError(PosSeccionMesaError):
    """Error cuando se intenta eliminar una mesa que está siendo usada."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La mesa está en uso"
    default_code = "MESSEC_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La mesa está en uso",
                "errors": [
                    {
                        "code": "MESSEC_005",
                        "message": "No se puede eliminar la mesa porque está siendo usada",
                        "solution": "Elimine o reasigne las relaciones que están usando la mesa",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaCapacidadExcedidaError(PosSeccionMesaError):
    """Error cuando la sección ya alcanzó su capacidad máxima de mesas."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Capacidad de mesas excedida"
    default_code = "MESSEC_007"

    def __init__(self, capacidad=None, actual=None, detail=None, code=None):
        if detail is None:
            msg = "La sección no tiene cupo disponible para más mesas"
            if capacidad is not None and actual is not None:
                msg = (
                    f"La sección alcanzó su capacidad máxima de {capacidad} mesas "
                    f"(actualmente tiene {actual}). No hay cupos pendientes."
                )
            detail = {
                "message": "Capacidad de mesas excedida",
                "errors": [
                    {
                        "code": "MESSEC_007",
                        "message": msg,
                        "solution": "Aumente la capacidad de la sección o elimine mesas existentes",
                        "field": "seccion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosSeccionMesaInactivaError(PosSeccionMesaError):
    """Error cuando la mesa existe pero está inactiva."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Mesa inactiva"
    default_code = "MESSEC_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Mesa inactiva",
                "errors": [
                    {
                        "code": "MESSEC_008",
                        "message": "La mesa se encuentra inactiva.",
                        "solution": "Active la mesa o seleccione una mesa activa.",
                        "field": "mesa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
