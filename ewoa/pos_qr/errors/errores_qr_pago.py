"""Errores del checkout / pago QR con Wompi."""

from rest_framework import status
from rest_framework.exceptions import APIException


class QrPagoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en pago QR"
    default_code = "QRPAGO_000"


class QrPagoConfigError(QrPagoError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "QRPAGO_010"


class QrPagoValidationError(QrPagoError):
    default_code = "QRPAGO_002"


class QrPagoNotFoundError(QrPagoError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "QRPAGO_404"


class QrPagoFirmaInvalidaError(QrPagoError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "QRPAGO_401"
