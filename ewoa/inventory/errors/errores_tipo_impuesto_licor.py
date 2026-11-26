"""Errores personalizados para TipoImpuestoLicor."""

from rest_framework import status


class TipoImpuestoLicorError(Exception):
    """Error base para TipoImpuestoLicor."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en tipo de impuesto licor"

    def __init__(
        self, message="Error en tipo de impuesto licor", detail=None, code=None
    ):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TILIC_000"
        self.detail = self._build_detail(detail)
        super().__init__(self.message)

    def _build_detail(self, detail):
        if isinstance(detail, dict) and "errors" in detail:
            return detail

        errors = []

        if isinstance(detail, dict):
            for field, messages in detail.items():
                normalized_messages = (
                    messages if isinstance(messages, list) else [messages]
                )
                for message in normalized_messages:
                    if isinstance(message, dict):
                        errors.append(
                            {
                                "code": message.get("code", self.default_code),
                                "message": message.get("message", self.message),
                                "solution": message.get(
                                    "solution", self.DEFAULT_SOLUTION
                                ),
                                "field": message.get("field", field),
                            }
                        )
                    else:
                        errors.append(
                            {
                                "code": self.default_code,
                                "message": str(message),
                                "solution": self.DEFAULT_SOLUTION,
                                "field": field,
                            }
                        )
        else:
            normalized_messages = (
                detail if isinstance(detail, list) else [detail] if detail else []
            )
            for message in normalized_messages:
                errors.append(
                    {
                        "code": self.default_code,
                        "message": str(message) if message else self.message,
                        "solution": self.DEFAULT_SOLUTION,
                        "field": "general",
                    }
                )

        if not errors:
            errors.append(
                {
                    "code": self.default_code,
                    "message": self.message,
                    "solution": self.DEFAULT_SOLUTION,
                    "field": "general",
                }
            )

        return {"message": self.message, "errors": errors}


class TipoImpuestoLicorPermissionError(TipoImpuestoLicorError):
    """Error de permisos para TipoImpuestoLicor."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tipos de impuesto licor",
            detail=detail
            or {
                "message": "No tiene acceso a tipos de impuesto licor",
                "errors": [
                    {
                        "code": "TILIC_001",
                        "message": "No tiene permiso",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tipos de impuesto licor",
                        "field": "permiso",
                    }
                ],
            },
            code="TILIC_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class TipoImpuestoLicorDuplicateError(TipoImpuestoLicorError):
    """Error cuando ya existe un tipo de impuesto licor con la misma descripción."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or "Tipo de impuesto existente"
        super().__init__(
            message="Tipo de impuesto licor ya existente",
            detail=detail
            or {
                "message": "Tipo de impuesto licor ya existente",
                "errors": [
                    {
                        "code": "TILIC_002",
                        "message": custom_message,
                        "solution": "Verificar que la descripción sea única",
                        "field": campo,
                    }
                ],
            },
            code="TILIC_002",
        )


class TipoImpuestoLicorNotFoundError(TipoImpuestoLicorError):
    """Error cuando no se encuentra el tipo de impuesto licor."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tipo de impuesto licor",
            detail=detail
            or {
                "message": "No se halló tipo de impuesto licor",
                "errors": [
                    {
                        "code": "TILIC_003",
                        "message": "Tipo de impuesto no existe",
                        "solution": "Verificar tipo de impuesto licor no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TILIC_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class TipoImpuestoLicorRequiredFieldError(TipoImpuestoLicorError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TILIC_004",
                        "message": "Dato requerido",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TILIC_004",
        )


class TipoImpuestoLicorInUseError(TipoImpuestoLicorError):
    """Error cuando el tipo de impuesto licor está siendo usada."""

    def __init__(self, detail=None):
        super().__init__(
            message="Tipo de impuesto licor está siendo usado, no se permite eliminar",
            detail=detail
            or {
                "message": "Tipo de impuesto licor está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "TILIC_005",
                        "message": "Tipo de impuesto en uso",
                        "solution": "Consultar los productos asociados. No pueden estar asociados al tipo de impuesto para eliminarlo",
                        "field": "campo",
                    }
                ],
            },
            code="TILIC_005",
        )


class TipoImpuestoLicorCreateError(TipoImpuestoLicorError):
    """Error general al crear tipo de impuesto licor."""

    def __init__(self, message="Error al crear tipo de impuesto licor", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TILIC_006",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TILIC_006",
        )


class TipoImpuestoLicorUpdateError(TipoImpuestoLicorError):
    """Error general al actualizar tipo de impuesto licor."""

    def __init__(
        self, message="Error al modificar tipo de impuesto licor", detail=None
    ):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TILIC_007",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TILIC_007",
        )


class TipoImpuestoLicorDeleteError(TipoImpuestoLicorError):
    """Error general al eliminar tipo de impuesto licor."""

    def __init__(self, message="Error al eliminar tipo de impuesto licor", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TILIC_008",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TILIC_008",
        )


class TipoImpuestoLicorValidationError(TipoImpuestoLicorError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TILIC_009",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TILIC_009",
        )


class TipoImpuestoLicorInvalidDataError(TipoImpuestoLicorError):
    """Error cuando los datos son inválidos (año, tarifa, etc.)."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or f"{campo} no válido"
        super().__init__(
            message=custom_message,
            detail=detail
            or {
                "message": custom_message,
                "errors": [
                    {
                        "code": "TILIC_006",
                        "message": custom_message,
                        "solution": f"Proporcione un valor válido para {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TILIC_006",
        )
