"""Constantes de integración WooCommerce (claves en ``configuracion`` y operaciones)."""

from enum import Enum


class WooCommerceOperacion(str, Enum):
    WEBHOOKS = "1"
    PRODUCTOS = "2"
    IMAGENES = "3"


# Claves en tabla configuracion (tenant)
WC_HOST = "wc_host"
WC_CONSUMER_KEY = "wc_consumer_key"
WC_CONSUMER_SECRET = "wc_consumer_secret"
WC_SIGNATURE_SECRET = "wc_signature_secret"
WC_VERSION = "wc_version"
WC_AUTH_QUERY_STRING = "wc_auth_query_string"
WC_REGISTRAR_CATEGORIAS_GRUPOS = "wc_registrar_categorias_grupos"
WC_PRECIO_NUMERO = "wc_precio_numero"
WC_LIMITE_BATCH = "wc_limite_batch"
WC_BODEGAS_STOCK_IDS = "wc_bodegas_stock_ids"
WC_MAPEO_DESCRIPCION = "wc_mapeo_campo_descripcion"
WC_MAPEO_DESCRIPCION_CORTA = "wc_mapeo_campo_descripcion_corta"
WC_FILTRAR_SOLO_CON_REFERENCIA = "wc_filtrar_solo_con_referencia"

# IDs de atributos Woo (se persisten tras crearlos en la tienda)
WC_ID_ATRIBUTO_COLOR = "wc_id_atributo_color"
WC_NOMBRE_ATRIBUTO_COLOR = "wc_nombre_atributo_color"
WC_ENVIAR_ATRIBUTO_COLOR = "wc_enviar_atributo_color"

DEFAULT_WC_VERSION = "wc/v3"
DEFAULT_BATCH_LIMIT = 100
DEFAULT_PRECIO_NUMERO = 1

# Mapeo descripción (equivalente legacy ProcesoProductos.CAMPO_ADICIONAL_*)
MAPEO_NO_DEFINIDO = 0
MAPEO_REFERENCIA = 1

WEBHOOK_ORDER_CREATED_NAME = "ErpWeb_OrdenCreada"
WEBHOOK_ORDER_CREATED_TOPIC = "order.created"
WEBHOOK_ORDER_UPDATED_NAME = "ErpWeb_OrdenActualizada"
WEBHOOK_ORDER_UPDATED_TOPIC = "order.updated"
WEBHOOK_ORDER_DELIVERY_PATH = "/woocommerce/orders/webhook/"
