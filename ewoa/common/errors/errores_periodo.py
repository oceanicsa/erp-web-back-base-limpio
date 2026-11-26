"""
Errores personalizados para el modelo Período.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PeriodoError(APIException):
    """Clase base para errores de Período."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en período"
    default_code = "periodo_error"


class PeriodoPermissionError(PeriodoError):
    """Error de permisos para período."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a períodos"
    default_code = "periodo_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a períodos",
                "errors": [
                    {
                        "code": "PER_001",
                        "message": "No tiene permiso para acceder a períodos",
                        "solution": "Comunicarse con el administrador y solicitar acceso a períodos",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoAlreadyExistsError(PeriodoError):
    """Error cuando el período ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período ya existente"
    default_code = "periodo_already_exists"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Período ya existente",
                "errors": [
                    {
                        "code": "PER_002",
                        "message": (
                            f"Ya existe el periodo {anio}-{str(mes).zfill(2)}"
                            if anio and mes
                            else "Ya existe período"
                        ),
                        "solution": "Verificar periodo dado",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoRequiredFieldError(PeriodoError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "periodo_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "PER_004",
                        "message": "Se debe proporcionar un valor para año y mes y ser válido",
                        "solution": "Proporcione un valor válido para el campo año y mes",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoHasExistingError(PeriodoError):
    """Error cuando ya hay períodos y se envían año/mes."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Ya hay períodos existentes"
    default_code = "periodo_has_existing"

    def __init__(self, ultimo_anio=None, ultimo_mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Ya hay períodos existentes",
                "errors": [
                    {
                        "code": "PER_007",
                        "message": (
                            f"Ya existen períodos. Último período: {ultimo_anio}-{str(ultimo_mes).zfill(2)}. "
                            "No se debe proporcionar año y mes."
                            if ultimo_anio and ultimo_mes
                            else "Ya existen períodos. No se debe proporcionar año y mes."
                        ),
                        "solution": "Omitir año y mes para crear el siguiente período automáticamente",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoCreateError(PeriodoError):
    """Error al crear período."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear período"
    default_code = "periodo_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear período",
                "errors": [
                    {
                        "code": "PER_006",
                        "message": mensaje or "Datos no válidos",
                        "solution": solucion
                        or "Verificar los datos e intente nuevamente",
                        "field": campo or "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoNotFoundError(PeriodoError):
    """Error cuando el período no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló período"
    default_code = "periodo_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló período",
                "errors": [
                    {
                        "code": "PER_003",
                        "message": "No existe período",
                        "solution": "Verificar período no se haya eliminado. Recargar datos.",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoUpdateError(PeriodoError):
    """Error al modificar período."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar período"
    default_code = "periodo_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar período",
                "errors": [
                    {
                        "code": "PER_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoAlreadyClosedError(PeriodoError):
    """Error cuando el período ya está cerrado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período ya está cerrado"
    default_code = "periodo_already_closed"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Período ya está cerrado",
                "errors": [
                    {
                        "code": "PER_006",
                        "message": (
                            f"El periodo ya está cerrado {anio}-{str(mes).zfill(2)}"
                            if anio and mes
                            else "El período ya está cerrado"
                        ),
                        "solution": "Verificar período a cerrar",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoAlreadyOpenError(PeriodoError):
    """Error cuando el período ya está abierto."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período ya está abierto"
    default_code = "periodo_already_open"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Período ya está abierto",
                "errors": [
                    {
                        "code": "PER_006",
                        "message": (
                            f"El periodo ya está abierto {anio}-{str(mes).zfill(2)}"
                            if anio and mes
                            else "El período ya está abierto"
                        ),
                        "solution": "Verificar período a re-aperturar",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PeriodoClosedError(PeriodoError):
    """Error cuando el período está cerrado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La fecha debe corresponder a un periodo abierto"
    default_code = "PER_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La fecha debe corresponder a un periodo abierto",
                "errors": [
                    {
                        "code": "PER_007",
                        "message": "La fecha debe corresponder a un periodo abierto",
                        "solution": "Verificar que el periodo esté abierto",
                        "field": "periodo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
