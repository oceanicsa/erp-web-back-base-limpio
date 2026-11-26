from rest_framework import status
from rest_framework.exceptions import APIException


class ActividadEconomicaError(APIException):
    """Clase base para errores de Actividad Económica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en actividad económica"
    default_code = "actividad_economica_error"


class ActividadEconomicaPermissionError(ActividadEconomicaError):
    """Error de permisos para actividad económica"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a actividades económicas"
    default_code = "actividad_economica_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a actividades económicas",
                "errors": [
                    {
                        "code": "ACTECO_001",
                        "message": "No tiene permiso para acceder actividades económicas",
                        "solution": "Comunicarse con el administrador y solicitar acceso a actividades económicas",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaAlreadyExistsError(ActividadEconomicaError):
    """Error cuando la actividad económica ya existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Actividad económica ya existente"
    default_code = "actividad_economica_already_exists"

    def __init__(self, codigo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Actividad económica ya existente",
                "errors": [
                    {
                        "code": "ACTECO_002",
                        "message": (
                            f"Ya existe actividad económica {codigo}"
                            if codigo
                            else "Ya existe actividad económica"
                        ),
                        "solution": "Verificar código de la actividad económica",
                        "field": "codigo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaRequiredFieldError(ActividadEconomicaError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "actividad_economica_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            detalle_campo = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "ACTECO_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {detalle_campo}"
                            if campo
                            else "Proporcione un valor válido para el campo"
                        ),
                        "field": detalle_campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaCreateError(ActividadEconomicaError):
    """Error al crear actividad económica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear actividad económica"
    default_code = "actividad_economica_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear actividad económica",
                "errors": [
                    {
                        "code": "ACTECO_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaValidationError(ActividadEconomicaError):
    """Error de validación de actividad económica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en actividad económica"
    default_code = "actividad_economica_validation"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación en actividad económica",
                "errors": [
                    {
                        "code": "ACTECO_008",
                        "message": mensaje or "Error de validación",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": campo or "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaNotFoundError(ActividadEconomicaError):
    """Error cuando la actividad económica no existe"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló actividad económica"
    default_code = "actividad_economica_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló actividad económica",
                "errors": [
                    {
                        "code": "ACTECO_003",
                        "message": "No existe actividad económica",
                        "solution": "Verificar actividad económica no se haya eliminado. Recargar datos.",
                        "field": "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaUpdateError(ActividadEconomicaError):
    """Error al modificar actividad económica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar actividad económica"
    default_code = "actividad_economica_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar actividad económica",
                "errors": [
                    {
                        "code": "ACTECO_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaDeleteError(ActividadEconomicaError):
    """Error al eliminar actividad económica"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar actividad económica"
    default_code = "actividad_economica_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar actividad económica",
                "errors": [
                    {
                        "code": "ACTECO_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class ActividadEconomicaInUseError(ActividadEconomicaError):
    """Error cuando la actividad económica está siendo usada"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Actividad económica está siendo usada, no se permite eliminar"
    default_code = "actividad_economica_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Actividad económica está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "ACTECO_005",
                        "message": "Actividad económica está siendo usada",
                        "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                        "field": "actividad_economica",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
