"""Errores personalizados para ICUI."""

from rest_framework import status


class IcuiError(Exception):
    """Error base para ICUI."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en ICUI"

    def __init__(self, message="Error en ICUI", detail=None, code=None):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TARICU_000"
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


class IcuiPermissionError(IcuiError):
    """Error de permisos para ICUI."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tarifas ICUI",
            detail=detail
            or {
                "message": "No tiene acceso a tarifas ICUI",
                "errors": [
                    {
                        "code": "TARICU_001",
                        "message": "No tiene permiso para acceder a tarifas ICUI",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tarifas ICUI",
                        "field": "permiso",
                    }
                ],
            },
            code="TARICU_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class IcuiNotFoundError(IcuiError):
    """Error cuando no se encuentra la tarifa ICUI."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tarifa ICUI",
            detail=detail
            or {
                "message": "No se halló tarifa ICUI",
                "errors": [
                    {
                        "code": "TARICU_003",
                        "message": "No existe tarifa ICUI",
                        "solution": "Verificar tarifa ICUI no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TARICU_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class IcuiRequiredFieldError(IcuiError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TARICU_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TARICU_004",
        )


class IcuiDuplicateError(IcuiError):
    """Error cuando ya existe una tarifa ICUI para el mismo año."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or "Ya existe tarifa ICUI para este año"
        super().__init__(
            message="Tarifa ICUI ya existente para este año",
            detail=detail
            or {
                "message": "Tarifa ICUI ya existente para este año",
                "errors": [
                    {
                        "code": "TARICU_002",
                        "message": custom_message,
                        "solution": "Verificar año ingresado o modificar tarifa existente",
                        "field": campo,
                    }
                ],
            },
            code="TARICU_002",
        )


class IcuiValidationError(IcuiError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARICU_006",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARICU_006",
        )


class IcuiInUseError(IcuiError):
    """Error cuando la tarifa ICUI está siendo usada."""

    def __init__(self, detail=None):
        super().__init__(
            message="Tarifa ICUI está siendo usada, no se permite eliminar",
            detail=detail
            or {
                "message": "Tarifa ICUI está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "TARICU_005",
                        "message": "Tarifa ICUI está siendo usada",
                        "solution": "Consultar los productos asociados. No pueden estar asociados a la tarifa para eliminarla",
                        "field": "campo",
                    }
                ],
            },
            code="TARICU_005",
        )


class IcuiCreateError(IcuiError):
    """Error general al crear tarifa ICUI."""

    def __init__(self, message="Error al crear tarifa ICUI", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARICU_007",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARICU_007",
        )


class IcuiUpdateError(IcuiError):
    """Error general al actualizar tarifa ICUI."""

    def __init__(self, message="Error al modificar tarifa ICUI", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARICU_008",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARICU_008",
        )


class IcuiDeleteError(IcuiError):
    """Error general al eliminar tarifa ICUI."""

    def __init__(self, message="Error al eliminar tarifa ICUI", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARICU_009",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARICU_009",
        )
