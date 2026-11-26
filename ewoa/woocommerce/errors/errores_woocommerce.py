"""Errores de la integración WooCommerce."""

from rest_framework import status
from rest_framework.exceptions import APIException


class WooCommerceError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en integración WooCommerce"
    default_code = "woocommerce_error"


class WooCommerceConfigError(WooCommerceError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Configuración WooCommerce incompleta o inválida"
    default_code = "woocommerce_config"


class WooCommerceConnectionError(WooCommerceError):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "No se pudo conectar con WooCommerce"
    default_code = "woocommerce_connection"


class WooCommerceSyncError(WooCommerceError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error al sincronizar con WooCommerce"
    default_code = "woocommerce_sync"
