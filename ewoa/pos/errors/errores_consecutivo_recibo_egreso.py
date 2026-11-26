"""Errores API — Consecutivo recibos egreso POS (CONEGR_*)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosConsecutivoReciboEgresoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en consecutivo recibo egreso POS"
    default_code = "CONEGR_000"


class PosConsecutivoReciboEgresoPermissionError(PosConsecutivoReciboEgresoError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "CONEGR_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso al consecutivo de recibos de egreso",
                "errors": [
                    {
                        "code": "CONEGR_001",
                        "message": "No tiene permiso para esta operación",
                        "solution": "Solicite al administrador el permiso correspondiente",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosConsecutivoReciboEgresoRequiredFieldError(PosConsecutivoReciboEgresoError):
    default_code = "CONEGR_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "general"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "CONEGR_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {field_name}",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosConsecutivoReciboEgresoDuplicadoBodegaError(PosConsecutivoReciboEgresoError):
    default_code = "CONEGR_002"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "La bodega ya tiene consecutivo configurado",
                "errors": [
                    {
                        "code": "CONEGR_002",
                        "message": "Ya existe registro de consecutivo para esta bodega",
                        "solution": "Utilice modificar en lugar de crear o elija otra bodega",
                        "field": "bodega",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosConsecutivoReciboEgresoNotFoundError(PosConsecutivoReciboEgresoError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "CONEGR_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló consecutivo",
                "errors": [
                    {
                        "code": "CONEGR_003",
                        "message": "No existe consecutivo recibo egreso",
                        "solution": "Verifique el identificador o cree el registro",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosConsecutivoReciboEgresoConsecutivoInvalidoError(
    PosConsecutivoReciboEgresoError
):
    default_code = "CONEGR_006"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Consecutivo no válido",
                "errors": [
                    {
                        "code": "CONEGR_006",
                        "message": "El consecutivo debe ser un entero mayor o igual a 0",
                        "solution": "Envíe un número entero >= 0",
                        "field": "consecutivo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosConsecutivoReciboEgresoDeleteAllError(PosConsecutivoReciboEgresoError):
    default_code = "CONEGR_009"

    def __init__(self, mensaje: str | None = None, solucion: str | None = None):
        detail = {
            "message": "Error al eliminar consecutivos masivamente",
            "errors": [
                {
                    "code": "CONEGR_009",
                    "message": mensaje or "No se pudo completar la eliminación masiva",
                    "solution": solucion
                    or "Verifique que ningún registro esté en uso e intente nuevamente",
                    "field": "general",
                }
            ],
        }
        super().__init__(detail=detail, code="CONEGR_009")
