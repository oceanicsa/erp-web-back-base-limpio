"""Errores de configuración Portal Pagos / Wompi."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException


class PasarelaWompiError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "PASWOM_000"
    default_detail = {
        "message": "Error en configuración Wompi",
        "errors": [
            {
                "code": "PASWOM_000",
                "message": "Error en configuración Wompi",
                "field": "pasarela",
            }
        ],
    }

    def __init__(
        self, code: str, message: str, *, field: str = "pasarela", solution: str = ""
    ):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "field": field,
                    **({"solution": solution} if solution else {}),
                }
            ],
        }
        super().__init__(detail=detail)
        self.detail = detail


class PasarelaWompiPermissionError(PasarelaWompiError):
    status_code = status.HTTP_403_FORBIDDEN

    def __init__(self):
        super().__init__(
            "PASWOM_001",
            "Solo un administrador puede gestionar la pasarela de pagos.",
            field="permisos",
            solution="Inicie sesión con un usuario administrador.",
        )


class PasarelaWompiCredencialesInvalidasError(PasarelaWompiError):
    def __init__(self, message: str | None = None):
        super().__init__(
            "PASWOM_002",
            message
            or "Las credenciales de Wompi no son válidas. Verifique llaves y ambiente.",
            field="credenciales",
            solution="Revise la llave pública, privada y de eventos en el panel de Wompi.",
        )


class PasarelaWompiDatoRequeridoError(PasarelaWompiError):
    def __init__(self, campo: str):
        super().__init__(
            "PASWOM_003",
            f"El campo {campo} es obligatorio.",
            field=campo,
        )


class PasarelaWompiNoListaError(PasarelaWompiError):
    def __init__(self):
        super().__init__(
            "PASWOM_004",
            "Configure y valide Wompi en Portal Pagos antes de activar el pago obligatorio por QR.",
            field="pos_qr_pago_obligatorio",
            solution="Configuración general → Portal Pagos.",
        )


class PasarelaWompiFormaPagoQrFaltanteError(PasarelaWompiError):
    def __init__(self):
        super().__init__(
            "PASWOM_006",
            (
                "Debe existir una forma de pago activa «QR» antes de activar "
                "el pago obligatorio por QR."
            ),
            field="forma_pago",
            solution=(
                "Configuración → Formas de pago: cree o active una forma de pago "
                "con descripción «QR» (para ventas)."
            ),
        )


class PasarelaWompiPedidosQrDeshabilitadosError(PasarelaWompiError):
    def __init__(self):
        super().__init__(
            "PASWOM_007",
            "Habilite «Pedidos por QR» antes de activar el pago obligatorio por QR.",
            field="pos_qr_pedidos_habilitados",
            solution="Configuración general → POS → Pedidos por QR.",
        )


class PasarelaWompiWebhookIndexError(PasarelaWompiError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    def __init__(self, message: str | None = None):
        super().__init__(
            "PASWOM_005",
            message
            or (
                "No se pudo registrar el índice del webhook Wompi en la BD "
                "compartida. El pago QR no recibirá confirmaciones."
            ),
            field="webhook_index",
            solution=(
                "En admin-back ejecute: "
                "python manage.py migrate core 0060_pasarela_wompi_webhook_index"
            ),
        )
