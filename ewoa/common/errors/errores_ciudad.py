"""Errores personalizados para Ciudad."""

from rest_framework import status


class CiudadError(Exception):
    """Clase base para errores de ciudad."""

    def __init__(
        self,
        message="Error en ciudad",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="CIU_000",
    ):
        self.message = message
        self.detail = detail or {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "solution": "Verifique los datos e intente nuevamente",
                    "field": "general",
                }
            ],
        }
        self.status_code = status_code
        self.default_code = code
        super().__init__(self.message)


class CiudadPermissionError(CiudadError):
    """Error de permisos para ciudad."""

    def __init__(self, message="CIU_001"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_001",
                    "message": "No tiene permiso para acceder ciudades",
                    "solution": "Comunicarse con el administrador y solicitar acceso a ciudades",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="CIU_001",
        )


class CiudadDuplicateError(CiudadError):
    """Error de ciudad duplicada."""

    def __init__(self, field="descripcion", message="Ciudad ya existente"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_002",
                    "message": "Ya existe ciudad",
                    "solution": "Verificar",
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_002",
        )


class CiudadRequiredFieldError(CiudadError):
    """Error de campo requerido para ciudad."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_004",
                    "message": "Se debe proporcionar un valor.",
                    "solution": f"Proporcione un valor válido para el campo {field_name}",
                    "field": field_name,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_004",
        )


class CiudadCreateError(CiudadError):
    """Error al crear ciudad."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear ciudad"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_005",
                    "message": mensaje or "Error interno al crear ciudad",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_005",
        )


class CiudadUpdateError(CiudadError):
    """Error al modificar ciudad."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar ciudades"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_006",
                    "message": mensaje or "Error interno al modificar ciudad",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_006",
        )


class CiudadValidationError(CiudadError):
    """Error de validación para ciudad."""

    def __init__(self, errors_dict):
        message = "Error de validación en ciudad"
        normalized = []
        for field, entries in errors_dict.items():
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                normalized.append(
                    {
                        "code": entry.get("code", "CIU_007"),
                        "message": entry.get(
                            "message", "Error de validación en ciudad"
                        ),
                        "solution": entry.get(
                            "solution", "Verifique los datos e intente nuevamente"
                        ),
                        "field": field,
                    }
                )
        detail = {"message": message, "errors": normalized}
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_007",
        )


class CiudadInUseError(CiudadError):
    """Error de ciudad en uso."""

    def __init__(self, message="Ciudad está siendo usada, no se permite eliminar"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_005",
                    "message": "Ciudad está siendo usada",
                    "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_005",
        )


class CiudadDeleteError(CiudadError):
    """Error al eliminar ciudad."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar Ciudad"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_009",
                    "message": mensaje or "Error interno al eliminar ciudad",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_009",
        )


class CiudadNotFoundError(CiudadError):
    """Error de ciudad no encontrada."""

    def __init__(self, message="No se halló ciudad"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_003",
                    "message": "No existe ciudad",
                    "solution": "Verificar que la ciudad no se haya eliminado. Recargar datos.",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="CIU_003",
        )


class CiudadRegionNotFoundError(CiudadError):
    """Error de región no encontrada para ciudad."""

    def __init__(self, message="Región no existe"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CIU_010",
                    "message": "La región especificada no existe",
                    "solution": "Verificar que la región existe en el sistema",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CIU_010",
        )
