"""
Errores personalizados para el modelo TipoDocumento.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class TipoDocumentoError(APIException):
    """Clase base para errores de TipoDocumento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en tipo documento"
    default_code = "tipo_documento_error"


class TipoDocumentoPermissionError(TipoDocumentoError):
    """Error de permisos para tipo documento."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a Tipos Documentos INV"
    default_code = "tipo_documento_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a Tipos Documentos INV",
                "errors": [
                    {
                        "code": "TIPDINV_001",
                        "message": "No tiene permiso para acceder Tipos Documentos INV",
                        "solution": "Comunicarse con el administrador y solicitar acceso a Tipos Documentos INV",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoAlreadyExistsError(TipoDocumentoError):
    """Error cuando el tipo documento ya existe."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo Documento INV ya existente"
    default_code = "tipo_documento_already_exists"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Tipo Documento INV ya existente",
                "errors": [
                    {
                        "code": "TIPDINV_002",
                        "message": "Ya existe Tipo Documento INV",
                        "solution": f"Verificar que el campo {campo_nombre} no esté duplicado",
                        "field": campo or "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoRequiredFieldError(TipoDocumentoError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "tipo_documento_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TIPDINV_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo_nombre}",
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoCreateError(TipoDocumentoError):
    """Error al crear tipo documento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear Tipos Documentos INV"
    default_code = "tipo_documento_create"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear Tipos Documentos INV",
                "errors": [
                    {
                        "code": "TIPDINV_008",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoUpdateError(TipoDocumentoError):
    """Error al modificar tipo documento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar Tipo Documento INV"
    default_code = "tipo_documento_update"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al modificar Tipo Documento INV",
                "errors": [
                    {
                        "code": "TIPDINV_007",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoNotFoundError(TipoDocumentoError):
    """Error cuando el tipo documento no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló Tipo Documento INV"
    default_code = "tipo_documento_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló Tipo Documento INV",
                "errors": [
                    {
                        "code": "TIPDINV_003",
                        "message": "No existe Tipo Documento INV",
                        "solution": "Verificar que el Tipo Documento INV no se haya eliminado. Recargar datos.",
                        "field": "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoDeleteError(TipoDocumentoError):
    """Error al eliminar tipo documento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar Tipo Documento INV"
    default_code = "tipo_documento_delete"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al eliminar Tipo Documento INV",
                "errors": [
                    {
                        "code": "TIPDINV_009",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": campo or "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoInUseError(TipoDocumentoError):
    """Error cuando el tipo documento está siendo usado."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Tipo Documento INV está siendo usado, no se permite eliminar"
    default_code = "tipo_documento_in_use"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tipo Documento INV está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "TIPDINV_005",
                        "message": "Tipo Documento INV está siendo usado",
                        "solution": "Consultar los documentos de inventario asociados al Tipo Documento INV. No pueden estar asociados al Tipo Documento INV para eliminarlo",
                        "field": "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoValidationError(TipoDocumentoError):
    """Error de validación de reglas de negocio."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "tipo_documento_validation"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Datos no válidos",
                "errors": [
                    {
                        "code": "TIPDINV_006",
                        "message": mensaje or "Datos no válidos",
                        "solution": solucion or "Verificar los datos ingresados",
                        "field": campo or "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoDuplicateError(TipoDocumentoError):
    """Error al duplicar tipo documento."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al duplicar el tipo de documento"
    default_code = "tipo_documento_duplicate"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al duplicar el tipo de documento",
                "errors": [
                    {
                        "code": "TIPDINV_010",
                        "message": mensaje or "mensaje de error",
                        "solution": solucion or "información para solucionar",
                        "field": "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TipoDocumentoInactiveError(TipoDocumentoError):
    """Error cuando el tipo de documento está inactivo"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El tipo de documento debe estar activo para eliminar"
    default_code = "TIPDINV_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El tipo de documento debe estar activo para eliminar",
                "errors": [
                    {
                        "code": "TIPDINV_007",
                        "message": "El tipo de documento debe estar activo para eliminar",
                        "solution": "Verificar que el tipo de documento esté activo",
                        "field": "tipo_documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
