"""Errores API — sugerencia forma de pago recibos POS."""

from rest_framework import status
from rest_framework.exceptions import APIException

_CAMPO_ETIQUETA = {
    "tipo_recibo": "tipo de recibo",
    "documento": "documento",
    "tercero": "tercero",
}


class PosFormaPagoSugeridaError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No fue posible sugerir la forma de pago"
    default_code = "FORPAG_SUG_000"


class PosFormaPagoSugeridaPermissionError(PosFormaPagoSugeridaError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "FORPAG_SUG_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para consultar la sugerencia",
                "errors": [
                    {
                        "code": "FORPAG_SUG_001",
                        "message": "No tiene permiso para realizar esta consulta",
                        "solution": (
                            "Comuníquese con el administrador del sistema para "
                            "que le asigne los permisos necesarios en recibos."
                        ),
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosFormaPagoSugeridaRequiredFieldError(PosFormaPagoSugeridaError):
    default_code = "FORPAG_SUG_004"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            etiqueta = _CAMPO_ETIQUETA.get(campo, "información obligatoria")
            detail = {
                "message": "Falta información obligatoria",
                "errors": [
                    {
                        "code": "FORPAG_SUG_004",
                        "message": f"Debe indicar {etiqueta}.",
                        "solution": "Complete la información solicitada e intente de nuevo.",
                        "field": campo or "general",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosFormaPagoSugeridaTipoReciboInvalidoError(PosFormaPagoSugeridaError):
    default_code = "FORPAG_SUG_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El tipo de recibo no es válido",
                "errors": [
                    {
                        "code": "FORPAG_SUG_005",
                        "message": (
                            "Solo puede elegir entre recibo de ingreso o recibo "
                            "de egreso."
                        ),
                        "solution": (
                            "Seleccione si el recibo corresponde a un ingreso "
                            "o a un egreso."
                        ),
                        "field": "tipo_recibo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosFormaPagoSugeridaNotFoundError(PosFormaPagoSugeridaError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "FORPAG_SUG_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No hay forma de pago sugerida",
                "errors": [
                    {
                        "code": "FORPAG_SUG_003",
                        "message": "No se encontró una forma de pago para sugerir",
                        "solution": (
                            "Configure la forma de pago en el tercero o registre "
                            "un recibo anterior con la forma de pago deseada."
                        ),
                        "field": "forma_de_pago",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
