"""
Errores de pedidos QR públicos.
"""

from rest_framework import status
from rest_framework.exceptions import APIException

from ewoa.pos_qr.constants import CONFIG_POS_QR_PEDIDOS_HABILITADOS


class QrOrderError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en pedido QR"
    default_code = "QRORD_000"


class QrOrderConfigError(QrOrderError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "QRORD_010"


class QrPedidosTipoDocumentoFaltanteError(QrOrderConfigError):
    """No se puede activar pedidos QR sin tipo de documento POS."""

    def __init__(self):
        super().__init__(
            detail={
                "message": "No puede activar pedidos por QR sin tipo de documento",
                "errors": [
                    {
                        "code": "QRORD_010",
                        "message": "Falta tipo de documento para pedidos QR",
                        "solution": (
                            "En Configuración general → POS seleccione el "
                            "«Tipo de documento por defecto en POS», o asígnelo "
                            "en la configuración POS de cada bodega."
                        ),
                        "field": "pos_tipo_documento",
                    }
                ],
            }
        )


class QrOrderValidationError(QrOrderError):
    default_code = "QRORD_002"


class QrOrderDuplicateError(QrOrderError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "QRORD_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Pedido duplicado",
                "errors": [
                    {
                        "code": "QRORD_003",
                        "message": "Este pedido ya fue registrado",
                        "solution": "Espere la confirmación del local",
                        "field": "idempotency_key",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrOrderProductError(QrOrderError):
    default_code = "QRORD_004"


def detalle_local_no_recibe_pedidos_qr() -> dict:
    """Mensaje para comensal: el local no está en turno de atención QR."""
    return {
        "message": "El restaurante no puede recibir pedidos en este momento",
        "errors": [
            {
                "code": "QRORD_005",
                "message": (
                    "En este momento el local no está atendiendo pedidos desde la mesa."
                ),
                "solution": "Solicite ayuda a su mesero para realizar el pedido.",
                "field": "pedido",
            }
        ],
    }


class QrOrderUnavailableError(QrOrderError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "QRORD_005"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = detalle_local_no_recibe_pedidos_qr()
        super().__init__(detail=detail, code=code)


class QrOrdersDisabledError(QrOrderError):
    """Pedidos QR desactivados en configuración general de la empresa."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "QRORD_011"

    def __init__(self, *, public: bool = False, detail=None, code=None):
        if detail is None:
            if public:
                detail = {
                    "message": "Pedidos desde la mesa no disponibles",
                    "errors": [
                        {
                            "code": "QRORD_011",
                            "message": (
                                "El restaurante no está recibiendo pedidos por código QR "
                                "en este momento"
                            ),
                            "solution": "Solicite ayuda al mesero para ordenar",
                            "field": "pedidos_qr",
                        }
                    ],
                }
            else:
                detail = {
                    "message": "Recepción de pedidos QR desactivada",
                    "errors": [
                        {
                            "code": "QRORD_011",
                            "message": (
                                "Active la opción en Configuración general → POS: "
                                "«Recibir pedidos por QR»"
                            ),
                            "solution": (
                                f"Configure {CONFIG_POS_QR_PEDIDOS_HABILITADOS} "
                                "en valor_booleano = true"
                            ),
                            "field": CONFIG_POS_QR_PEDIDOS_HABILITADOS,
                        }
                    ],
                }
        super().__init__(detail=detail, code=code)


class QrOrderAlreadyPaidError(QrOrderError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "QRORD_020"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Este pedido ya fue pagado",
                "errors": [
                    {
                        "code": "QRORD_020",
                        "message": (
                            "El pedido de esta mesa ya está pagado. "
                            "Los cambios se hacen en caja, no desde el celular."
                        ),
                        "solution": "Solicite al mesero cualquier ajuste",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrOrderPaymentInProgressError(QrOrderError):
    """Comensal intenta agregar ítems mientras hay checkout Wompi pendiente."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "QRORD_021"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Pago en curso",
                "errors": [
                    {
                        "code": "QRORD_021",
                        "message": (
                            "Hay un cobro en proceso para este pedido. "
                            "Termine o cancele el pago antes de agregar productos."
                        ),
                        "solution": "Complete el pago o espere a que expire",
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class QrMesaOcupadaError(QrOrderError):
    """Mesa con cuenta abierta del mesero; el comensal no puede pedir por QR."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "QRORD_030"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Mesa en uso",
                "errors": [
                    {
                        "code": "QRORD_030",
                        "message": (
                            "Esta mesa ya tiene una cuenta abierta. "
                            "Solicite ayuda a su mesero para realizar el pedido."
                        ),
                        "solution": "Contacte al mesero del restaurante",
                        "field": "mesa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
