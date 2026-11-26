"""Errores personalizados para País."""

from rest_framework import status


class PaisError(Exception):
    """Clase base para errores de país."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en país"

    def __init__(
        self,
        message="Error en país",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="PAI_000",
    ):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status_code
        self.default_code = code
        self.detail = self._build_detail(detail)
        super().__init__(self.message)

    def _build_detail(self, detail):
        if isinstance(detail, dict) and "errors" in detail:
            return {
                "message": detail.get("message", self.message),
                "errors": [self._normalize_entry(entry) for entry in detail["errors"]],
            }

        if isinstance(detail, dict):
            errors = []
            for field, entries in detail.items():
                normalized_entries = entries if isinstance(entries, list) else [entries]
                for entry in normalized_entries:
                    errors.append(self._normalize_entry(entry, field))
            if errors:
                return {"message": self.message, "errors": errors}

        if detail is not None:
            entries = detail if isinstance(detail, list) else [detail]
            errors = [self._normalize_entry(entry, "general") for entry in entries]
            return {"message": self.message, "errors": errors}

        return {
            "message": self.message,
            "errors": [
                {
                    "code": self.default_code,
                    "message": self.message,
                    "solution": self.DEFAULT_SOLUTION,
                    "field": "general",
                }
            ],
        }

    def _normalize_entry(self, entry, fallback_field="general"):
        if isinstance(entry, dict):
            return {
                "code": entry.get("code", self.default_code),
                "message": entry.get("message", self.message),
                "solution": entry.get("solution", self.DEFAULT_SOLUTION),
                "field": entry.get("field", fallback_field),
            }

        return {
            "code": self.default_code,
            "message": str(entry),
            "solution": self.DEFAULT_SOLUTION,
            "field": fallback_field,
        }


class PaisPermissionError(PaisError):
    """Error de permisos para país."""

    def __init__(self, message="No tiene acceso a países"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_001",
                    "message": "No tiene permiso para acceder países",
                    "solution": "Comunicarse con el administrador y solicitar acceso a países",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="PAI_001",
        )


class PaisDuplicateError(PaisError):
    """Error de país duplicado."""

    def __init__(self, field="descripcion", message="País ya existente"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_002",
                    "message": "Ya existe país",
                    "solution": "Verificar",
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_002",
        )


class PaisRequiredFieldError(PaisError):
    """Error de campo requerido para país."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_004",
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
            code="PAI_004",
        )


class PaisCreateError(PaisError):
    """Error al crear país."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear paises"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_005",
                    "message": mensaje or "Error interno al crear país",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_005",
        )


class PaisUpdateError(PaisError):
    """Error al modificar país."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar países"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_006",
                    "message": mensaje or "Error interno al modificar país",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_006",
        )


class PaisValidationError(PaisError):
    """Error de validación para país."""

    def __init__(self, errors_dict):
        message = "Error de validación en país"
        super().__init__(
            message=message,
            detail=errors_dict,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_007",
        )


class PaisInUseError(PaisError):
    """Error de país en uso."""

    def __init__(self, message="País está siendo usado, no se permite eliminar"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_005",
                    "message": "País está siendo usado",
                    "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_005",
        )


class PaisDeleteError(PaisError):
    """Error al eliminar país."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar pais"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_009",
                    "message": mensaje or "Error interno al eliminar país",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="PAI_009",
        )


class PaisNotFoundError(PaisError):
    """Error de país no encontrado."""

    def __init__(self, message="No se halló país"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "PAI_003",
                    "message": "No existe país",
                    "solution": "Verificar que el país no se haya eliminado. Recargar datos.",
                    "field": "pais",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="PAI_003",
        )
