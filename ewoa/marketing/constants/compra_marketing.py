"""Clases de documento que cuentan como compra para campañas de marketing."""

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

# Ventas que alimentan inactividad, visitas y métricas de comportamiento de compra.
CLASES_DOCUMENTO_COMPRA_MARKETING = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_REMISION_VENTA,
    TipoDocumentoConstants.CLASE_PEDIDO_VENTA,
)

# Solo documentos cerrados que generan visita automática (comportamiento POS/FV).
CLASES_DOCUMENTO_VISITA_MARKETING = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_REMISION_VENTA,
)
