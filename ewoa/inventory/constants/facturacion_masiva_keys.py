"""
Claves de configuración — facturación masiva.
"""

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

CONFIG_USAR_FACTURACION_MASIVA = "usar_facturacion_masiva"

CLASES_TIPO_DOCUMENTO_FACTURACION_MASIVA = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_REMISION_VENTA,
)

PERMISO_GESTIONAR = "inventory.gestionar_facturacion_masiva"
PERMISO_GENERAR = "inventory.generar_facturacion_masiva"

EVENTO_WS_FACTURACION_MASIVA = "facturacion_masiva_ejecucion"
