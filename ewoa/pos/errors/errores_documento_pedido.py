"""
Errores al cerrar/eliminar pedidos POS (mesa / comanda).
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosDocumentoPedidoError(APIException):
    """Clase base."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al cerrar o eliminar el pedido POS"
    default_code = "pos_documento_pedido_error"


class PosPedidoComandadoAdminRequiredError(PosDocumentoPedidoError):
    """Solo administrador puede cerrar/eliminar un pedido ya comandado."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "POSDOC_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para cerrar o eliminar este pedido",
                "errors": [
                    {
                        "code": "POSDOC_001",
                        "message": (
                            "Solo un usuario con rol Administrador puede cerrar "
                            "o eliminar un pedido que ya fue comandado."
                        ),
                        "solution": (
                            "Solicite a un administrador que cierre la mesa "
                            "o elimine el pedido."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code or self.default_code)


class PosPedidoElectronicoAdminRequiredError(PosDocumentoPedidoError):
    """Solo administrador puede eliminar factura electrónica no enviada a DIAN."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "POSDOC_002"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para eliminar este documento electrónico",
                "errors": [
                    {
                        "code": "POSDOC_002",
                        "message": (
                            "Solo un usuario con rol Administrador puede eliminar "
                            "un documento electrónico que aún no ha sido enviado a la DIAN."
                        ),
                        "solution": (
                            "Solicite a un administrador que elimine el documento."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code or self.default_code)
