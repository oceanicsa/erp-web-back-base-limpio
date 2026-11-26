"""Servicios de facturas de compra por correo.

Cron recomendado (cada minuto por tenant activo):

    * * * * * python manage.py procesar_correos_factura_compra
"""

from ewoa.inventory.services.correo_factura_compra.config_service import (
    CorreoFacturaCompraConfigService,
)
from ewoa.inventory.services.correo_factura_compra.procesador_service import (
    CorreoFacturaProcesadorService,
)

__all__ = [
    "CorreoFacturaCompraConfigService",
    "CorreoFacturaProcesadorService",
]
