"""
Constantes integración ERP Pyme (HU #1).
"""

from __future__ import annotations

# Orígenes de documento en el historial de envíos.
ORIGEN_INVENTORY = "inventory"
ORIGEN_CXC = "cxc"

# Estados internos del envío (CA11).
PENDIENTE_ENVIO = 0
ENVIADO_OK = 1
ERROR_ENVIO = 2
EN_PROCESO = 3

# Estados en los que no debe crearse otro envío (cerrar + pagar, reintentos).
ESTADOS_NO_REENVIO = (ENVIADO_OK, EN_PROCESO)

ESTADO_ENVIO_DISPLAY = {
    PENDIENTE_ENVIO: "Pendiente de envío",
    ENVIADO_OK: "Enviado correctamente",
    ERROR_ENVIO: "Error en el envío",
    EN_PROCESO: "En proceso",
}

MENSAJE_BLOQUEO_EDICION = (
    "Este documento no puede ser editado porque ya fue enviado a Contabilidad "
    "en el ERP Pyme."
)

# URL fija Oceanic sistext (por tenant se guarda en config; este es el default sugerido).
ERP_PYME_URL_API_DEFAULT = "http://api.oceanicsa.com:8000/"

# Pasarela Oceanic sistext: origen 52 (sistema externo). Trazabilidad UNNO en info_json.
ERP_PYME_ORIGEN_UNNO = 52

# Categorías funcionales mencionadas en la HU (referencia para la UI).
CATEGORIA_PEDIDO = "pedido"
CATEGORIA_FACTURA_VENTA = "factura_venta"
CATEGORIA_NC_FACTURA_VENTA = "nc_factura_venta"
CATEGORIA_FACTURA_COMPRA = "factura_compra"
CATEGORIA_NC_FACTURA_COMPRA = "nc_factura_compra"
CATEGORIA_FACTURA_GASTOS = "factura_gastos"
CATEGORIA_DOC_SOPORTE_GASTOS = "documento_soporte_gastos"
CATEGORIA_RECIBO_CAJA = "recibo_caja"
