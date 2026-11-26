"""Endpoints autenticados para disparar sincronización WooCommerce."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.woocommerce.errors import WooCommerceError
from ewoa.woocommerce.models.sync_log import WooCommerceSyncLog
from ewoa.woocommerce.serializers.sync import (
    ProductoEnvioMarcadoSerializer,
    WooCommerceImageSyncSerializer,
    WooCommerceProductosEnvioSerializer,
    WooCommerceProductSyncSerializer,
    WooCommerceSyncLogSerializer,
)
from ewoa.woocommerce.services.image_sync_service import ImageSyncService
from ewoa.woocommerce.services.product_envio_service import ProductEnvioService
from ewoa.woocommerce.services.product_sync_service import ProductSyncService
from ewoa.woocommerce.services.webhook_sync_service import WebhookSyncService


class WooCommerceSyncViewSet(CustomModelViewSet):
    """
    Sincronización manual con WooCommerce.

    - POST .../sincronizar-productos/
    - GET  .../productos-envio/
    - POST .../enviar-productos/
    - POST .../sincronizar-webhooks/
    - POST .../sincronizar-imagenes/
    - GET  .../ (historial de logs)
    """

    queryset = WooCommerceSyncLog.objects.all()
    serializer_class = WooCommerceSyncLogSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @action(detail=False, methods=["post"], url_path="sincronizar-productos")
    def sincronizar_productos(self, request):
        ser = WooCommerceProductSyncSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = getattr(request.user, "username", None)
        result = ProductSyncService().sincronizar(
            filtros=ser.validated_data.get("filtros"),
            usuario_username=username,
        )
        return Response(result, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="productos-envio")
    def productos_envio(self, request):
        """Lista productos ya marcados para enviar a la tienda."""
        items = ProductEnvioService.listar_marcados()
        ser = ProductoEnvioMarcadoSerializer(items, many=True)
        return Response(ser.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="enviar-productos")
    def enviar_productos(self, request):
        """Marca visibilidad e-commerce y sincroniza solo los productos de la lista."""
        ser = WooCommerceProductosEnvioSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = getattr(request.user, "username", None)
        try:
            result = ProductEnvioService.sincronizar_seleccionados(
                ser.validated_data["items"],
                usuario_username=username,
            )
        except ValueError as exc:
            raise WooCommerceError(detail={"message": str(exc)}) from exc
        return Response(result, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="sincronizar-webhooks")
    def sincronizar_webhooks(self, request):
        username = getattr(request.user, "username", None)
        result = WebhookSyncService().sincronizar(usuario_username=username)
        return Response(result, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="sincronizar-imagenes")
    def sincronizar_imagenes(self, request):
        ser = WooCommerceImageSyncSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = getattr(request.user, "username", None)
        result = ImageSyncService().sincronizar(
            codigos=ser.validated_data["codigos"],
            usuario_username=username,
        )
        return Response(result, status=status.HTTP_200_OK)
