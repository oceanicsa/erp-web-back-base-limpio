"""Errores personalizados para Region (Región)."""

from rest_framework import status


class RegionError(Exception):
    """Clase base para errores de Region."""

    def __init__(
        self,
        message="Error en región",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="REGDEP_000",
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


class RegionPermissionError(RegionError):
    """Error de permisos para región."""

    def __init__(self, message="No tiene acceso a regiones"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_001",
                    "message": "No tiene permiso para acceder regiones",
                    "solution": "Comunicarse con el administrador y solicitar acceso a regiones",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="REGDEP_001",
        )


class RegionDuplicateError(RegionError):
    """Error de región duplicada."""

    def __init__(self, field="descripcion", message="Región ya existente"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_002",
                    "message": "Ya existe región",
                    "solution": "Verificar",
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_002",
        )


class RegionRequiredFieldError(RegionError):
    """Error de campo requerido para región."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_004",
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
            code="REGDEP_004",
        )


class RegionCreateError(RegionError):
    """Error al crear región."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear región"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_005",
                    "message": mensaje or "Error interno al crear región",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_005",
        )


class RegionUpdateError(RegionError):
    """Error al modificar región."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar región"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_006",
                    "message": mensaje or "Error interno al modificar región",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_006",
        )


class RegionValidationError(RegionError):
    """Error de validación para región."""

    def __init__(self, errors_dict):
        message = "Error de validación en región"
        normalized = []
        for field, entries in errors_dict.items():
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                normalized.append(
                    {
                        "code": entry.get("code", "REGDEP_007"),
                        "message": entry.get(
                            "message", "Error de validación en región"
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
            code="REGDEP_007",
        )


class RegionInUseError(RegionError):
    """Error de región en uso."""

    def __init__(self, message="Región está siendo usada, no se permite eliminar"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_005",
                    "message": "Región está siendo usada",
                    "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_005",
        )


class RegionDeleteError(RegionError):
    """Error al eliminar región."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar región"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_009",
                    "message": mensaje or "Error interno al eliminar región",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_009",
        )


class RegionNotFoundError(RegionError):
    """Error de región no encontrada."""

    def __init__(self, message="No se halló región"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_003",
                    "message": "No existe región",
                    "solution": "Verificar que la región no se haya eliminado. Recargar datos.",
                    "field": "region",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="REGDEP_003",
        )


class RegionPaisNotFoundError(RegionError):
    """Error de país no encontrado para región."""

    def __init__(self, message="País no existe"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "REGDEP_010",
                    "message": "El país especificado no existe",
                    "solution": "Verificar que el país existe en el sistema",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REGDEP_010",
        )
