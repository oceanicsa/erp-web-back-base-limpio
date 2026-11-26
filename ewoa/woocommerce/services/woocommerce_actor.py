"""Usuario de servicio para documentos creados desde WooCommerce."""

from __future__ import annotations

from django.contrib.auth import get_user_model

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.woocommerce.errors import WooCommerceConfigError

CONFIG_WOOCOMMERCE_SERVICE_USER = "woocommerce_usuario_servicio"


def get_woocommerce_service_user():
    """
    Usuario con permisos de inventario que registra pedidos Woo.
    Configurar en ConfiguracionGeneral: woocommerce_usuario_servicio = <user_id>.
    """
    User = get_user_model()
    user_id = ConfiguracionGeneral.get_int(
        CONFIG_WOOCOMMERCE_SERVICE_USER, default=None
    )
    if user_id:
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user:
            return user

    user = User.objects.filter(is_active=True).order_by("id").first()
    if user:
        return user

    raise WooCommerceConfigError(
        detail={
            "message": "Pedidos WooCommerce no configurados",
            "errors": [
                {
                    "code": "WC_ORD_010",
                    "message": "No hay usuario de servicio para importar pedidos",
                    "solution": (
                        f"Configure {CONFIG_WOOCOMMERCE_SERVICE_USER} en configuración general "
                        "con el ID de un usuario activo con permisos de inventario"
                    ),
                    "field": CONFIG_WOOCOMMERCE_SERVICE_USER,
                }
            ],
        }
    )
