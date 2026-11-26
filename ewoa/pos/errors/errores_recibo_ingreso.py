"""Errores API — Recibos de ingreso POS (RECING_*)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosReciboIngresoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en recibo ingreso POS"
    default_code = "RECING_000"


class PosReciboIngresoPermissionError(PosReciboIngresoError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "RECING_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a recibos de ingreso",
                "errors": [
                    {
                        "code": "RECING_001",
                        "message": "No tiene permiso para esta operación",
                        "solution": "Solicite al administrador el permiso correspondiente",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoRequiredFieldError(PosReciboIngresoError):
    default_code = "RECING_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "general"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "RECING_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": f"Proporcione un valor válido para el campo {field_name}",
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoNotFoundError(PosReciboIngresoError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "RECING_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló recibo de ingreso",
                "errors": [
                    {
                        "code": "RECING_003",
                        "message": "No existe recibo de ingreso",
                        "solution": "Verifique el identificador",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoValorInvalidoError(PosReciboIngresoError):
    default_code = "RECING_006"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Valor no válido",
                "errors": [
                    {
                        "code": "RECING_006",
                        "message": "El valor debe ser un entero mayor a 0",
                        "solution": "Envíe un número entero > 0",
                        "field": "valor",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoAnuladoNoEditableError(PosReciboIngresoError):
    default_code = "RECING_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Recibo anulado",
                "errors": [
                    {
                        "code": "RECING_007",
                        "message": "No se permite modificar un recibo anulado",
                        "solution": "El documento ya fue anulado",
                        "field": "anulado",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoSinConsecutivoError(PosReciboIngresoError):
    default_code = "RECING_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Sin consecutivo configurado",
                "errors": [
                    {
                        "code": "RECING_008",
                        "message": "No hay consecutivo de recibo ingreso para la bodega",
                        "solution": "Configure primero el consecutivo de recibo ingreso",
                        "field": "bodega",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosReciboIngresoNumeroDuplicadoError(PosReciboIngresoError):
    default_code = "RECING_009"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Consecutivo en conflicto",
                "errors": [
                    {
                        "code": "RECING_009",
                        "message": "El número de recibo ya existe para la bodega",
                        "solution": (
                            "Ajuste el consecutivo de recibo ingreso a un valor "
                            "igual o mayor al último número emitido"
                        ),
                        "field": "numero",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
