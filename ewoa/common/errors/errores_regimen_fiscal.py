from rest_framework import status
from rest_framework.exceptions import APIException


class RegimenFiscalError(APIException):
    """Clase base para errores de Régimen Fiscal"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en régimen fiscal"
    default_code = "regimen_fiscal_error"


class RegimenFiscalPermissionError(RegimenFiscalError):
    """Error de permisos para régimen fiscal"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a regímenes fiscales"
    default_code = "regimen_fiscal_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a regímenes fiscales",
                "errors": [
                    {
                        "code": "REGFIS_001",
                        "message": "No tiene permiso para acceder regímenes fiscales",
                        "solution": "Comunicarse con el administrador y solicitar acceso a regímenes fiscales",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalAlreadyExistsError(RegimenFiscalError):
    """Error cuando el régimen fiscal ya existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Régimen fiscal ya existente"
    default_code = "regimen_fiscal_already_exists"

    def __init__(self, descripcion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Régimen fiscal ya existente",
                "errors": [
                    {
                        "code": "REGFIS_002",
                        "message": (
                            f"Ya existe régimen fiscal {descripcion}"
                            if descripcion
                            else "Ya existe régimen fiscal"
                        ),
                        "solution": "Verificar descripción del régimen fiscal",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalNotFoundError(RegimenFiscalError):
    """Error cuando el régimen fiscal no existe"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló régimen fiscal"
    default_code = "regimen_fiscal_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló régimen fiscal",
                "errors": [
                    {
                        "code": "REGFIS_003",
                        "message": "Régimen fiscal no existe",
                        "solution": "Verificar régimen fiscal no se haya eliminado. Recargar datos.",
                        "field": "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalRequiredFieldError(RegimenFiscalError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "regimen_fiscal_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "REGFIS_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {campo}"
                            if campo
                            else "Proporcione un valor válido para el campo descripcion"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalCreateError(RegimenFiscalError):
    """Error al crear régimen fiscal"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear regimen fiscal"
    default_code = "regimen_fiscal_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear regimen fiscal",
                "errors": [
                    {
                        "code": "REGFIS_005",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalUpdateError(RegimenFiscalError):
    """Error al modificar régimen fiscal"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar regimen fiscal"
    default_code = "regimen_fiscal_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar regimen fiscal",
                "errors": [
                    {
                        "code": "REGFIS_006",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalDeleteError(RegimenFiscalError):
    """Error al eliminar régimen fiscal"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar regimen fiscal"
    default_code = "regimen_fiscal_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar regimen fiscal",
                "errors": [
                    {
                        "code": "REGFIS_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalValidationError(RegimenFiscalError):
    """Error de validación de régimen fiscal"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en régimen fiscal"
    default_code = "regimen_fiscal_validation"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación en régimen fiscal",
                "errors": [
                    {
                        "code": "REGFIS_009",
                        "message": mensaje or "Error de validación",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": campo or "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class RegimenFiscalInUseError(RegimenFiscalError):
    """Error cuando el régimen fiscal está siendo usado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Régimen fiscal está siendo usado, no se permite eliminar"
    default_code = "regimen_fiscal_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Régimen fiscal está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "REGFIS_005",
                        "message": "Régimen fiscal está siendo usado",
                        "solution": "Consultar los diferentes modulos que utilizan este regimen fiscal",
                        "field": "regimen_fiscal",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
