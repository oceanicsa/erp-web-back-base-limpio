"""Errores personalizados para TarifaInc."""

from rest_framework import status


class TarifaIncError(Exception):
    """Error base para TarifaInc."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en tarifa INC"

    def __init__(self, message="Error en tarifa INC", detail=None, code=None):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TARINC_000"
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


class TarifaIncPermissionError(TarifaIncError):
    """Error de permisos para TarifaInc."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tarifas INC",
            detail=detail
            or {
                "message": "No tiene acceso a tarifas INC",
                "errors": [
                    {
                        "code": "TARINC_001",
                        "message": "No tiene permiso para crear tarifas INC",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tarifas INC",
                        "field": "permiso",
                    }
                ],
            },
            code="TARINC_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class TarifaIncNotFoundError(TarifaIncError):
    """Error cuando no se encuentra la tarifa INC."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tarifa INC",
            detail=detail
            or {
                "message": "No se halló tarifa INC",
                "errors": [
                    {
                        "code": "TARINC_003",
                        "message": "No existe tarifa INC",
                        "solution": "Verificar tarifa INC no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TARINC_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class TarifaIncRequiredFieldError(TarifaIncError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TARINC_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TARINC_004",
        )


class TarifaIncDuplicateError(TarifaIncError):
    """Error cuando ya existe una tarifa INC con la misma descripción o porcentaje."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or "Ya existe una tarifa INC con esta descripción"
        super().__init__(
            message="Tarifa INC ya existente",
            detail=detail
            or {
                "message": "Tarifa INC ya existente",
                "errors": [
                    {
                        "code": "TARINC_002",
                        "message": custom_message,
                        "solution": "Verificar que la descripción sea única",
                        "field": campo,
                    }
                ],
            },
            code="TARINC_002",
        )


class TarifaIncValidationError(TarifaIncError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARINC_006",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARINC_006",
        )


class TarifaIncInUseError(TarifaIncError):
    """Error cuando la tarifa INC está siendo usada."""

    def __init__(self, detail=None):
        super().__init__(
            message="Tarifa INC está siendo usada, no se permite eliminar",
            detail=detail
            or {
                "message": "Tarifa INC está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "TARINC_005",
                        "message": "Tarifa INC está siendo usada",
                        "solution": "Consultar los productos o terceros asociados. No pueden estar asociados a la tarifa para eliminarla",
                        "field": "campo",
                    }
                ],
            },
            code="TARINC_005",
        )


class TarifaIncCreateError(TarifaIncError):
    """Error general al crear tarifa INC."""

    def __init__(self, message="Error al crear tarifa INC", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARINC_007",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARINC_007",
        )


class TarifaIncUpdateError(TarifaIncError):
    """Error general al actualizar tarifa INC."""

    def __init__(self, message="Error al modificar tarifa INC", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARINC_008",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARINC_008",
        )


class TarifaIncDeleteError(TarifaIncError):
    """Error general al eliminar tarifa INC."""

    def __init__(self, message="Error al eliminar tarifa INC", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARINC_009",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARINC_009",
        )
