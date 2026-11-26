"""Errores personalizados para TasaDeImpuestos."""

from rest_framework import status


class TasaImpuestoError(Exception):
    """Error base para TasaDeImpuestos."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en tarifa IVA"

    def __init__(self, message="Error en tarifa IVA", detail=None, code=None):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TARIVA_000"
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


class TasaImpuestoPermissionError(TasaImpuestoError):
    """Error de permisos para TasaDeImpuestos."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tarifa IVA",
            detail=detail
            or {
                "message": "No tiene acceso a tarifa IVA",
                "errors": [
                    {
                        "code": "TARIVA_001",
                        "message": "No tiene permiso para acceder a tarifa IVA",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tarifa IVA",
                        "field": "permiso",
                    }
                ],
            },
            code="TARIVA_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class TasaImpuestoNotFoundError(TasaImpuestoError):
    """Error cuando no se encuentra la tarifa IVA."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tarifa IVA",
            detail=detail
            or {
                "message": "No se halló tarifa IVA",
                "errors": [
                    {
                        "code": "TARIVA_003",
                        "message": "No existe tarifa IVA",
                        "solution": "Verificar tarifa IVA no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TARIVA_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class TasaImpuestoRequiredFieldError(TasaImpuestoError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TARIVA_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TARIVA_004",
        )


class TasaImpuestoDuplicateError(TasaImpuestoError):
    """Error cuando ya existe una tarifa IVA con el mismo porcentaje."""

    _MESSAGES = {
        "porcentaje": {
            "message": "Ya existe tarifa IVA con este porcentaje",
            "solution": "Verificar porcentaje existente",
        },
    }

    def __init__(self, campo="porcentaje", detail=None):
        info = self._MESSAGES.get(campo, self._MESSAGES["porcentaje"])
        super().__init__(
            message="Tarifa IVA ya existente",
            detail=detail
            or {
                "message": "Tarifa IVA ya existente",
                "errors": [
                    {
                        "code": "TARIVA_002",
                        "message": info["message"],
                        "solution": info["solution"],
                        "field": campo,
                    }
                ],
            },
            code="TARIVA_002",
        )


class TasaImpuestoValidationError(TasaImpuestoError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIVA_006",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIVA_006",
        )


class TasaImpuestoInUseError(TasaImpuestoError):
    """Error cuando la tarifa IVA está siendo usada."""

    def __init__(self, detail=None):
        super().__init__(
            message="Tarifa IVA está siendo usada, no se permite eliminar",
            detail=detail
            or {
                "message": "Tarifa IVA está siendo usada, no se permite eliminar",
                "errors": [
                    {
                        "code": "TARIVA_005",
                        "message": "Tarifa IVA está siendo usada",
                        "solution": "Consultar los productos o terceros asociados. No pueden estar asociados a la tarifa para eliminarla",
                        "field": "campo",
                    }
                ],
            },
            code="TARIVA_005",
        )


class TasaImpuestoCreateError(TasaImpuestoError):
    """Error general al crear tarifa IVA."""

    def __init__(self, message="Error al crear tarifa IVA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIVA_008",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIVA_008",
        )


class TasaImpuestoUpdateError(TasaImpuestoError):
    """Error general al actualizar tarifa IVA."""

    def __init__(self, message="Error al modificar tarifa IVA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIVA_009",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIVA_009",
        )


class TasaImpuestoDeleteError(TasaImpuestoError):
    """Error general al eliminar tarifa IVA."""

    def __init__(self, message="Error al eliminar tarifa IVA", detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TARIVA_010",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TARIVA_010",
        )
