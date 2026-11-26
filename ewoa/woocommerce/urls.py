from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ewoa.woocommerce.views.connection import EcommerceConnectionViewSet
from ewoa.woocommerce.views.order_webhook import WooCommerceOrderWebhookView
from ewoa.woocommerce.views.sync import WooCommerceSyncViewSet

router = DefaultRouter()
router.register("conexion", EcommerceConnectionViewSet, basename="ecommerce-conexion")
router.register("sync", WooCommerceSyncViewSet, basename="woocommerce-sync")

urlpatterns = [
    path(
        "orders/webhook/",
        WooCommerceOrderWebhookView.as_view(),
        name="woocommerce-order-webhook",
    ),
    path("", include(router.urls)),
]
