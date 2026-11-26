"""Errores personalizados para IBUA Cabecera (DianIbuaImpuesto)."""

from rest_framework import status


class IbuaCabeceraError(Exception):
    """Error base para IBUA Cabecera."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en IBUA Cabecera"

    def __init__(self, message="Error en IBUA Cabecera", detail=None, code=None):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TARIBU_000"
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


class IbuaCabeceraPermissionError(IbuaCabeceraError):
    """Error de permisos para IBUA Cabecera."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tarifa IBUA",
            detail=detail
            or {
                "message": "No tiene acceso a tarifa IBUA",
                "errors": [
                    {
                        "code": "TARIBU_001",
                        "message": "No tiene permiso para acceder a tarifa IBUA",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tarifa IBUA",
                        "field": "permiso",
                    }
                ],
            },
            code="TARIBU_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class IbuaCabeceraNotFoundError(IbuaCabeceraError):
    """Error cuando no se encuentra la tarifa IBUA cabecera."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tarifa IBUA",
            detail=detail
            or {
                "message": "No se halló tarifa IBUA",
                "errors": [
                    {
                        "code": "TARIBU_003",
                        "message": "No existe tarifa IBUA",
                        "solution": "Verificar tarifa IBUA no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TARIBU_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class IbuaCabeceraRequiredFieldError(IbuaCabeceraError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TARIBU_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TARIBU_004",
        )


class IbuaCabeceraDuplicateError(IbuaCabeceraError):
    """Error cuando ya existe una tarifa IBUA con la misma descripción."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or "Ya existe tarifa IBUA con esta descripción"
        super().__init__(
            message="Tarifa IBUA ya existente",
            detail=detail
            or {
                "message": "Tarifa IBUA ya existente",
                "errors": [
                    {
                        "code": "TARIBU_002",
                        "message": custom_message,
                        "solution": "Verificar descripción única",
                        "field": campo,
                    }
                ],
            },
            code="TARIBU_002",
        )


class IbuaCabeceraValidationError(IbuaCabeceraError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIBU_006",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIBU_006",
        )


class IbuaCabeceraInUseError(IbuaCabeceraError):
    """Error cuando la tarifa IBUA cabecera está siendo usada."""

    def __init__(self, detail=None):
        super().__init__(
            message="Tarifa IBUA está siendo usada, no se permite eliminar",
            detail=detail
            or {
                "message": "Tarifa IBUA está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "TARIBU_005",
                        "message": "Tarifa IBUA está siendo usada",
                        "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                        "field": "campo",
                    }
                ],
            },
            code="TARIBU_005",
        )


class IbuaCabeceraCreateError(IbuaCabeceraError):
    """Error general al crear tarifa IBUA cabecera."""

    def __init__(self, message="Error al crear tarifa IBUA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIBU_007",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIBU_007",
        )


class IbuaCabeceraUpdateError(IbuaCabeceraError):
    """Error general al actualizar tarifa IBUA cabecera."""

    def __init__(self, message="Error al modificar tarifa IBUA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIBU_008",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIBU_008",
        )


class IbuaCabeceraDeleteError(IbuaCabeceraError):
    """Error general al eliminar tarifa IBUA cabecera."""

    def __init__(self, message="Error al eliminar tarifa IBUA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIBU_009",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIBU_009",
        )
