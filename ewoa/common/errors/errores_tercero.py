"""
Errores personalizados para el modelo Tercero.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class TerceroError(APIException):
    """Clase base para errores de Tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en tercero"
    default_code = "tercero_error"


class TerceroPermissionError(TerceroError):
    """Error de permisos para tercero."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a terceros"
    default_code = "tercero_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a terceros",
                "errors": [
                    {
                        "code": "TER_001",
                        "message": "No tiene permiso para acceder a terceros",
                        "solution": "Comunicarse con el administrador y solicitar acceso a terceros",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroRequiredFieldError(TerceroError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "tercero_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TER_004",
                        "message": f"Se debe proporcionar un valor para el campo {campo_nombre}",
                        "solution": f"Proporcione un valor válido para el campo {campo_nombre}",
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroAlreadyExistsError(TerceroError):
    """Error cuando el tercero ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tercero ya existente"
    default_code = "tercero_already_exists"

    def __init__(self, identificacion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Ya existe un tercero con este NIT o identificación",
                "errors": [
                    {
                        "code": "TER_002",
                        "message": f"El NIT o identificación '{identificacion}' ya está registrado en otro tercero de esta empresa.",
                        "solution": "Use otro número de identificación o busque el tercero existente para editarlo.",
                        "field": "nit",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroNotFoundError(TerceroError):
    """Error cuando no se encuentra el tercero."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló tercero"
    default_code = "tercero_not_found"

    def __init__(self, identificacion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló tercero",
                "errors": [
                    {
                        "code": "TER_003",
                        "message": "No existe tercero",
                        "solution": "Verificar tercero no se haya eliminado. Recargar datos.",
                        "field": "tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroInUseError(TerceroError):
    """Error cuando el tercero está en uso."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tercero está siendo usado, no se permite eliminar"
    default_code = "tercero_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tercero está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "TER_005",
                        "message": "Tercero está siendo usado",
                        "solution": "Consultar las facturas o movimientos del tercero. No pueden estar asociados al tercero para eliminarlo",
                        "field": "tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroCreateError(TerceroError):
    """Error al crear tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear tercero"
    default_code = "tercero_create_error"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear tercero",
                "errors": [
                    {
                        "code": "TER_006",
                        "message": mensaje
                        or "No se pudo crear el tercero. Revise que el NIT, correo y teléfono no estén duplicados.",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente. Si el error continúa, compruebe que no exista ya un tercero con el mismo NIT, correo o teléfono.",
                        "field": campo or "tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroUpdateError(TerceroError):
    """Error al actualizar tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar tercero"
    default_code = "tercero_update_error"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar tercero",
                "errors": [
                    {
                        "code": "TER_007",
                        "message": mensaje or "Error interno al modificar el tercero",
                        "solution": solucion
                        or "Verifique los datos e intente nuevamente",
                        "field": campo or "tercero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroDeleteError(TerceroError):
    """Error al eliminar tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar tercero"
    default_code = "tercero_delete_error"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            # Si se proporciona detail, usarlo directamente
            # Si no, construir el detail con la información proporcionada
            error_detail = {
                "code": "TER_008",
                "message": mensaje or "Error interno al eliminar el tercero",
                "solution": solucion or "Verifique los datos e intente nuevamente",
                "field": campo or "tercero",
            }

            detail = {
                "message": "Error al eliminar tercero",
                "errors": [error_detail],
            }

        super().__init__(detail=detail, code=code)


class TerceroInactiveError(TerceroError):
    """Error cuando el tercero está inactivo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tercero inactivo"
    default_code = "tercero_inactive"

    def __init__(self, tercero_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tercero inactivo",
                "errors": [
                    {
                        "code": "TER_007",
                        "message": f"El tercero {f'ID {tercero_id}' if tercero_id else 'seleccionado'} no está activo",
                        "solution": "Seleccione un tercero activo",
                        "field": "tercero",
                    }
                ],
            }

        super().__init__(detail=detail, code=code)


class TerceroValidationError(TerceroError):
    """Error de validación de tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en tercero"
    default_code = "tercero_validation_error"

    def __init__(self, errors=None, detail=None, code=None):
        if detail is None:
            default_errors = [
                {
                    "code": "TER_009",
                    "message": "Error de validación",
                    "solution": "Verifique los datos enviados",
                    "field": "tercero",
                }
            ]
            detail = {
                "message": "Error de validación en tercero",
                "errors": errors if isinstance(errors, list) else default_errors,
            }
        super().__init__(detail=detail, code=code)


class TerceroContratoValidationError(TerceroError):
    """Error de validación de contrato de tercero."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación en contrato"
    default_code = "tercero_contrato_validation_error"

    def __init__(self, errors=None, detail=None, code=None):
        if detail is None:
            default_errors = [
                {
                    "code": "TER_CON_001",
                    "message": "Error de validación",
                    "solution": "Verifique los datos enviados",
                    "field": "contrato",
                }
            ]
            detail = {
                "message": "Error de validación en contrato",
                "errors": errors if isinstance(errors, list) else default_errors,
            }
        super().__init__(detail=detail, code=code)


class TerceroContratoNotFoundError(TerceroError):
    """Error cuando no se encuentra el contrato de tercero."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Contrato de tercero no existe"
    default_code = "tercero_contrato_not_found"

    def __init__(self, contrato_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Contrato de tercero no existe",
                "errors": [
                    {
                        "code": "TERCON_003",
                        "message": f"Contrato de tercero no existe",
                        "solution": "Verificar que el contrato no se haya eliminado. Recargar datos.",
                        "field": "contrato",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroContratoInactiveError(TerceroError):
    """Error cuando el contrato de tercero está inactivo."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Contrato inactivo"
    default_code = "tercero_contrato_inactive"

    def __init__(self, contrato_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Contrato inactivo",
                "errors": [
                    {
                        "code": "TERCON_007",
                        "message": f"Contrato inactivo",
                        "solution": "Seleccione un contrato activo",
                        "field": "contrato",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TerceroContratoInvalidDataError(TerceroError):
    """Error cuando los datos del contrato son inválidos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "tercero_contrato_invalid_data"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Datos no válidos",
                "errors": [
                    {
                        "code": "TERCON_006",
                        "message": mensaje or "Datos no válidos",
                        "solution": solucion or "Verifique los datos del contrato",
                        "field": "contrato",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
