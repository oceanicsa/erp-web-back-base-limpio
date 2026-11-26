"""
Errores personalizados para el modelo FormaDePago.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class FormaPagoError(APIException):
    """Clase base para errores de FormaDePago."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en forma de pago"
    default_code = "forma_pago_error"


class FormaPagoPermissionError(FormaPagoError):
    """Error de permisos para forma de pago."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a formas de pago"
    default_code = "forma_pago_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a formas de pago",
                "errors": [
                    {
                        "code": "FORPAG_001",
                        "message": "No tiene permiso para acceder a formas de pago",
                        "solution": "Comunicarse con el administrador y solicitar acceso a formas de pago",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoAlreadyExistsError(FormaPagoError):
    """Error cuando la forma de pago ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Forma de pago ya existente"
    default_code = "forma_pago_already_exists"

    def __init__(self, descripcion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Forma de pago ya existente",
                "errors": [
                    {
                        "code": "FORPAG_002",
                        "message": (
                            f"Ya existe forma de pago {descripcion}"
                            if descripcion
                            else "Ya existe forma de pago"
                        ),
                        "solution": "Verificar",
                        "field": "descripcion",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoRequiredFieldError(FormaPagoError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "forma_pago_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "FORPAG_004",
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


class FormaPagoCreateError(FormaPagoError):
    """Error al crear forma de pago."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear forma de pago"
    default_code = "forma_pago_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear forma de pago",
                "errors": [
                    {
                        "code": "FORPAG_003",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoPlazosError(FormaPagoError):
    """Error en validación de plazos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Valores de plazo no válidos"
    default_code = "forma_pago_plazos"

    def __init__(self, info=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Valores de plazo no válidos",
                "errors": [
                    {
                        "code": "FORPAG_006",
                        "message": (
                            f"Valores de plazo no válidos: {info}"
                            if info
                            else "Valores de plazo no válidos"
                        ),
                        "solution": "Verificar que el plazo es cero o mayor a cero, el total de porcentaje de valor sea 100% y el total de porcentaje de IVA sea 100%",
                        "field": "plazos",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoUpdateError(FormaPagoError):
    """Error al modificar forma de pago."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar forma de pago"
    default_code = "forma_pago_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar forma de pago",
                "errors": [
                    {
                        "code": "FORPAG_005",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoNotFoundError(FormaPagoError):
    """Error cuando la forma de pago no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló forma de pago"
    default_code = "forma_pago_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló forma de pago",
                "errors": [
                    {
                        "code": "FORPAG_003",
                        "message": "No existe forma de pago",
                        "solution": "Verificar forma de pago no se haya eliminado. Recargar datos.",
                        "field": "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoDeleteError(FormaPagoError):
    """Error al eliminar forma de pago."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar forma de pago"
    default_code = "forma_pago_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar forma de pago",
                "errors": [
                    {
                        "code": "FORPAG_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoInUseError(FormaPagoError):
    """Error cuando la forma de pago está siendo usada."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Forma de pago está siendo usada, no se permite eliminar"
    default_code = "forma_pago_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Forma de pago está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "FORPAG_005",
                        "message": "La forma de pago está siendo usada (tercero, documento, bodega,recibo ingreso y egreso)",
                        "solution": "Consultar los diferentes modulos que utilizan la utilizan y desasociarla de ellos",
                        "field": "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class FormaPagoValidationError(FormaPagoError):
    """Error de validación de forma de pago"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en forma de pago"
    default_code = "forma_pago_validation"

    def __init__(self, errors=None, detail=None, code=None):
        if detail is None:
            default_errors = [
                {
                    "code": "FORPAG_008",
                    "message": "Error de validación",
                    "solution": "Verifique los datos enviados",
                    "field": "forma_pago",
                }
            ]
            detail = {
                "message": "Error de validación en forma de pago",
                "errors": errors if isinstance(errors, list) else default_errors,
            }
        super().__init__(detail=detail, code=code)


class FormaPagoInactiveError(FormaPagoError):
    """Error cuando la forma de pago está inactiva"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La forma de pago debe estar activa"
    default_code = "FORPAG_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La forma de pago debe estar activa",
                "errors": [
                    {
                        "code": "FORPAG_007",
                        "message": "La forma de pago debe estar activa",
                        "solution": "Verificar que la forma de pago esté activa",
                        "field": "forma_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
