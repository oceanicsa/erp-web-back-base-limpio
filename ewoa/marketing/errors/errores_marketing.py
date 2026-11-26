"""Errores tipados del módulo Servicio al Cliente."""

from rest_framework import status


def respuesta_error_marketing(
    message: str,
    *,
    code: str = "MKT_002",
    field: str = "general",
    solution: str = "Verifique los datos e intente nuevamente",
) -> dict:
    """Payload JSON estándar del módulo (message + errors + code)."""
    return {
        "message": message,
        "errors": [
            {
                "code": code,
                "message": message,
                "solution": solution,
                "field": field,
            }
        ],
    }


class MarketingError(Exception):
    """Base de los errores del módulo, con el formato de respuesta del ERP."""

    def __init__(
        self,
        message="Error en servicio al cliente",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="MKT_000",
        field="general",
        solution="Verifique los datos e intente nuevamente",
    ):
        self.message = message
        self.detail = detail or {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "solution": solution,
                    "field": field,
                }
            ],
        }
        self.status_code = status_code
        self.default_code = code
        super().__init__(self.message)


class MarketingPermissionError(MarketingError):
    def __init__(self, message="No tiene acceso al módulo de servicio al cliente"):
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="MKT_001",
            field="permiso",
            solution="Comunicarse con el administrador y solicitar acceso al módulo",
        )


class MarketingValidationError(MarketingError):
    """Errores de validación, normalizados desde un serializer o un servicio."""

    def __init__(self, errors_dict):
        message = "Error de validación en servicio al cliente"
        normalized = []
        for field, entries in (errors_dict or {}).items():
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                if isinstance(entry, dict):
                    normalized.append(
                        {
                            "code": entry.get("code", "MKT_002"),
                            "message": entry.get("message", message),
                            "solution": entry.get(
                                "solution", "Verifique los datos e intente nuevamente"
                            ),
                            "field": field,
                        }
                    )
                    continue
                normalized.append(
                    {
                        "code": "MKT_002",
                        "message": str(entry),
                        "solution": "Verifique los datos e intente nuevamente",
                        "field": field,
                    }
                )
        super().__init__(
            message=message,
            detail={"message": message, "errors": normalized},
            status_code=status.HTTP_400_BAD_REQUEST,
            code="MKT_002",
        )


class CuponNotFoundError(MarketingError):
    def __init__(self, message="No se halló el cupón"):
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="MKT_003",
            field="codigo",
            solution="Verifique el código del cupón",
        )


class CuponNoValidoError(MarketingError):
    def __init__(self, mensaje="El cupón no es válido", solucion=None):
        super().__init__(
            message=mensaje,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="MKT_004",
            field="codigo",
            solution=solucion or "Solicite un cupón vigente al cliente",
        )


class LimiteRedencionesError(MarketingError):
    def __init__(
        self,
        message="El cliente alcanzó el límite de cupones redimidos para esta campaña",
    ):
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="MKT_005",
            field="tercero",
            solution="Ajuste el límite de redenciones en la regla de campaña",
        )


class CupoMarketingExcedidoError(MarketingError):
    def __init__(
        self, mensaje="No hay cupo disponible para enviar campañas", solucion=None
    ):
        super().__init__(
            message=mensaje,
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            code="MKT_006",
            field="cupo",
            solution=solucion
            or "Amplíe el plan o espere el siguiente periodo de facturación",
        )


class ReglaCampaniaInvalidaError(MarketingError):
    def __init__(self, mensaje="La regla de campaña no es válida", campo="general"):
        super().__init__(
            message=mensaje,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="MKT_007",
            field=campo,
            solution="Complete los parámetros requeridos por el tipo de campaña",
        )


class VisitaDuplicadaError(MarketingError):
    def __init__(self, message="El documento ya tiene una visita registrada"):
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="MKT_008",
            field="documento",
            solution="No es necesario registrar la visita nuevamente",
        )


class MarketingNotFoundError(MarketingError):
    def __init__(self, message="No se halló el registro"):
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="MKT_009",
            solution="Verifique que el registro no se haya eliminado. Recargue los datos.",
        )
