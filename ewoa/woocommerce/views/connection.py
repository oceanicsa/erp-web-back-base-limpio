"""API del panel de configuración e-commerce."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.woocommerce.models.connection import EcommerceConnection
from ewoa.woocommerce.serializers.connection import (
    EcommerceConnectionReadSerializer,
    EcommerceConnectionSettingsSerializer,
    EcommerceConnectionWriteSerializer,
    EcommerceErpApiUrlSerializer,
    TestConnectionSerializer,
)
from ewoa.woocommerce.services.connection_service import ConnectionService


class EcommerceConnectionViewSet(ViewSet):
    """
    Panel autogestionable (una conexión por empresa).

    - GET    /conexion/              → configuración actual
    - PUT    /conexion/              → guardar credenciales (prueba antes de persistir)
    - PATCH  /conexion/erp-api-publica/  → persistir api_url (webhooks), sin requisito de conexión activa
    - POST   /conexion/probar/       → probar sin guardar
    - GET    /conexion/estado/       → badge + último sync (panel)
    - POST   /conexion/pausar/
    - POST   /conexion/activar/
    - POST   /conexion/desconectar/
    """

    permission_classes = [IsAuthenticated]

    def list(self, request):
        conn = ConnectionService.get_connection()
        if not conn:
            return Response(
                {
                    "configurado": False,
                    "status": "disconnected",
                    "api_url": ConnectionService.get_configured_api_base_url(),
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "configurado": True,
                **EcommerceConnectionReadSerializer(conn).data,
            }
        )

    def create(self, request):
        """Guardar o actualizar conexión (reemplaza PUT para compatibilidad DRF)."""
        return self._save(request)

    def update(self, request, pk=None):
        return self._save(request)

    def _save(self, request):
        ser = EcommerceConnectionWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        conn = ConnectionService.save_connection(ser.validated_data)
        return Response(
            EcommerceConnectionReadSerializer(conn).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["patch"], url_path="ajustes")
    def ajustes(self, request):
        ser = EcommerceConnectionSettingsSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        conn = ConnectionService.update_settings(ser.validated_data)
        return Response(EcommerceConnectionReadSerializer(conn).data)

    @action(detail=False, methods=["patch"], url_path="erp-api-publica")
    def erp_api_publica(self, request):
        """Persiste ``api_url`` para delivery_url de webhooks (no requiere conexión activa)."""
        ser = EcommerceErpApiUrlSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ConnectionService.set_configured_api_base_url(ser.validated_data["api_url"])
        ConnectionService._register_order_webhooks()
        return Response(
            {"api_url": ConnectionService.get_configured_api_base_url()},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="probar")
    def probar(self, request):
        ser = TestConnectionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        result = ConnectionService.test_connection(
            platform=data["platform"],
            store_url=data["store_url"],
            credentials=data["credentials"],
            query_string_auth=data.get("query_string_auth", False),
        )
        http_status = (
            status.HTTP_200_OK if result.get("ok") else status.HTTP_400_BAD_REQUEST
        )
        return Response(result, status=http_status)

    @action(detail=False, methods=["get"], url_path="estado")
    def estado(self, request):
        return Response(ConnectionService.get_status_payload())

    @action(detail=False, methods=["post"], url_path="pausar")
    def pausar(self, request):
        conn = ConnectionService.pause()
        return Response(EcommerceConnectionReadSerializer(conn).data)

    @action(detail=False, methods=["post"], url_path="activar")
    def activar(self, request):
        conn = ConnectionService.activate()
        return Response(EcommerceConnectionReadSerializer(conn).data)

    @action(detail=False, methods=["post"], url_path="desconectar")
    def desconectar(self, request):
        conn = ConnectionService.disconnect()
        return Response(EcommerceConnectionReadSerializer(conn).data)
