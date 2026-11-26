"""Errores personalizados para Tarifa Impuesto Cigarrillo."""

from rest_framework import status


class TarifaImpuestoCigarrilloError(Exception):
    """Error base para Tarifa Impuesto Cigarrillo."""

    DEFAULT_SOLUTION = "Verifique los datos e intente nuevamente"
    BASE_MESSAGE = "Error en tarifa impuesto cigarrillo"

    def __init__(
        self, message="Error en tarifa impuesto cigarrillo", detail=None, code=None
    ):
        self.raw_message = message
        self.message = message if isinstance(message, str) else self.BASE_MESSAGE
        self.status_code = status.HTTP_400_BAD_REQUEST
        self.default_code = code or "TICIG_000"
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
                [detail] if detail and not isinstance(detail, list) else (detail or [])
            )
            for message in normalized_messages:
                errors.append(
                    {
                        "code": self.default_code,
                        "message": str(message) if message else self.message,
                        "solution": self.DEFAULT_SOLUTION,
                        "field": "campo",
                    }
                )

        return {
            "message": self.message,
            "errors": (
                errors
                if errors
                else [
                    {
                        "code": self.default_code,
                        "message": self.message,
                        "solution": self.DEFAULT_SOLUTION,
                        "field": "campo",
                    }
                ]
            ),
        }


class TarifaImpuestoCigarrilloPermissionError(TarifaImpuestoCigarrilloError):
    """Error cuando el usuario no tiene permisos."""

    def __init__(self, detail=None):
        super().__init__(
            message="No tiene acceso a tarifas de impuesto cigarrillo",
            detail=detail
            or {
                "message": "No tiene acceso a tarifas de impuesto cigarrillo",
                "errors": [
                    {
                        "code": "TICIG_001",
                        "message": "No tiene permiso",
                        "solution": "Comunicarse con el administrador y solicitar acceso a tarifas de impuesto cigarrillo",
                        "field": "permiso",
                    }
                ],
            },
            code="TICIG_001",
        )
        self.status_code = status.HTTP_403_FORBIDDEN


class TarifaImpuestoCigarrilloDuplicateError(TarifaImpuestoCigarrilloError):
    """Error cuando ya existe una tarifa con los mismos datos."""

    def __init__(self, campo, message=None, detail=None):
        custom_message = message or "Tarifa impuesto existente"
        super().__init__(
            message="Tarifa de impuesto cigarrillo ya existente",
            detail=detail
            or {
                "message": "Tarifa de impuesto cigarrillo ya existente",
                "errors": [
                    {
                        "code": "TICIG_002",
                        "message": custom_message,
                        "solution": "Verificar que el año sea único",
                        "field": campo,
                    }
                ],
            },
            code="TICIG_002",
        )


class TarifaImpuestoCigarrilloNotFoundError(TarifaImpuestoCigarrilloError):
    """Error cuando no se encuentra la tarifa."""

    def __init__(self, detail=None):
        super().__init__(
            message="No se halló tarifa de impuesto cigarrillo",
            detail=detail
            or {
                "message": "No se halló tarifa de impuesto cigarrillo",
                "errors": [
                    {
                        "code": "TICIG_003",
                        "message": "Tarifa de impuesto no existe",
                        "solution": "Verificar tarifa de impuesto cigarrillo no se haya eliminado. Recargar datos.",
                        "field": "recurso",
                    }
                ],
            },
            code="TICIG_003",
        )
        self.status_code = status.HTTP_404_NOT_FOUND


class TarifaImpuestoCigarrilloRequiredFieldError(TarifaImpuestoCigarrilloError):
    """Error cuando faltan campos requeridos."""

    def __init__(self, campo, detail=None):
        super().__init__(
            message="Falta(n) dato(s) requerido(s)",
            detail=detail
            or {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "TICIG_004",
                        "message": "Dato requerido",
                        "solution": f"Proporcione un valor válido para el campo {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TICIG_004",
        )


class TarifaImpuestoCigarrilloInvalidDataError(TarifaImpuestoCigarrilloError):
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
                        "code": "TICIG_006",
                        "message": custom_message,
                        "solution": f"Proporcione un valor válido para {campo}",
                        "field": campo,
                    }
                ],
            },
            code="TICIG_006",
        )


class TarifaImpuestoCigarrilloCreateError(TarifaImpuestoCigarrilloError):
    """Error general al crear tarifa de impuesto cigarrillo."""

    def __init__(
        self, message="Error al crear tarifa de impuesto cigarrillo", detail=None
    ):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TICIG_007",
                        "message": message,
                        "solution": "Verifique los datos proporcionados e intente nuevamente",
                        "field": "campo",
                    }
                ],
            },
            code="TICIG_007",
        )


class TarifaImpuestoCigarrilloUpdateError(TarifaImpuestoCigarrilloError):
    """Error general al actualizar tarifa de impuesto cigarrillo."""

    def __init__(
        self, message="Error al actualizar tarifa de impuesto cigarrillo", detail=None
    ):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TICIG_008",
                        "message": message,
                        "solution": "Verifique los datos proporcionados e intente nuevamente",
                        "field": "campo",
                    }
                ],
            },
            code="TICIG_008",
        )


class TarifaImpuestoCigarrilloDeleteError(TarifaImpuestoCigarrilloError):
    """Error general al eliminar tarifa de impuesto cigarrillo."""

    def __init__(
        self, message="Error al eliminar tarifa de impuesto cigarrillo", detail=None
    ):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TICIG_009",
                        "message": message,
                        "solution": "Verifique que la tarifa no esté en uso e intente nuevamente",
                        "field": "campo",
                    }
                ],
            },
            code="TICIG_009",
        )


class TarifaImpuestoCigarrilloValidationError(TarifaImpuestoCigarrilloError):
    """Error de validación de datos."""

    def __init__(self, message, detail=None):
        super().__init__(
            message=message,
            detail=detail
            or {
                "message": message,
                "errors": [
                    {
                        "code": "TICIG_010",
                        "message": message,
                        "solution": "Verificar los datos proporcionados",
                        "field": "campo",
                    }
                ],
            },
            code="TICIG_010",
        )
