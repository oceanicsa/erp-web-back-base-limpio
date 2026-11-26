"""Serializers del panel de conexión e-commerce."""

from rest_framework import serializers

from ewoa.woocommerce.models.connection import EcommerceConnection, EcommercePlatform
from ewoa.woocommerce.services.connection_service import ConnectionService


class WooCommerceCredentialsSerializer(serializers.Serializer):
    consumer_key = serializers.CharField(
        max_length=500, required=False, allow_blank=True
    )
    consumer_secret = serializers.CharField(
        max_length=500, required=False, allow_blank=True
    )


class ShopifyCredentialsSerializer(serializers.Serializer):
    api_key = serializers.CharField(max_length=500, required=False, allow_blank=True)
    api_secret = serializers.CharField(max_length=500, required=False, allow_blank=True)
    access_token = serializers.CharField(
        max_length=500, required=False, allow_blank=True
    )


class TestConnectionSerializer(serializers.Serializer):
    platform = serializers.ChoiceField(choices=EcommercePlatform.choices)
    store_url = serializers.CharField(max_length=500)
    credentials = serializers.DictField(child=serializers.CharField(allow_blank=True))
    query_string_auth = serializers.BooleanField(required=False, default=False)


class EcommerceConnectionReadSerializer(serializers.ModelSerializer):
    credentials_configured = serializers.SerializerMethodField()
    has_webhook_secret = serializers.SerializerMethodField()
    api_url = serializers.SerializerMethodField()

    class Meta:
        model = EcommerceConnection
        fields = (
            "id",
            "platform",
            "status",
            "store_url",
            "credentials_configured",
            "has_webhook_secret",
            "sync_productos",
            "sync_terceros",
            "sync_transacciones",
            "sync_schedule_enabled",
            "sync_schedule_time",
            "batch_limit",
            "precio_numero",
            "registrar_categorias_grupos",
            "bodegas_stock_ids",
            "pedido_tipo_documento_id",
            "pedido_bodega_id",
            "api_url",
            "last_sync_at",
            "last_sync_status",
            "last_sync_summary",
            "last_connection_test_at",
            "last_connection_test_ok",
            "error_message",
            "connected_at",
            "paused_at",
            "disconnected_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_credentials_configured(self, obj: EcommerceConnection) -> bool:
        return bool(obj.credentials_encrypted)

    def get_has_webhook_secret(self, obj: EcommerceConnection) -> bool:
        return bool(obj.webhook_secret_encrypted)

    def get_api_url(self, obj: EcommerceConnection) -> str:
        return ConnectionService.get_configured_api_base_url()


class EcommerceConnectionWriteSerializer(serializers.Serializer):
    platform = serializers.ChoiceField(choices=EcommercePlatform.choices)
    store_url = serializers.CharField(max_length=500)
    credentials = serializers.DictField(child=serializers.CharField(allow_blank=True))
    query_string_auth = serializers.BooleanField(required=False, default=False)
    activate = serializers.BooleanField(required=False, default=True)

    sync_productos = serializers.BooleanField(required=False)
    sync_terceros = serializers.BooleanField(required=False)
    sync_transacciones = serializers.BooleanField(required=False)
    sync_schedule_enabled = serializers.BooleanField(required=False)
    sync_schedule_time = serializers.TimeField(required=False, allow_null=True)

    batch_limit = serializers.IntegerField(required=False, min_value=1, max_value=500)
    precio_numero = serializers.IntegerField(required=False, min_value=1, max_value=99)
    registrar_categorias_grupos = serializers.BooleanField(required=False)
    bodegas_stock_ids = serializers.CharField(
        required=False, allow_blank=True, max_length=500
    )
    pedido_tipo_documento_id = serializers.IntegerField(
        required=False, min_value=1, allow_null=True
    )
    pedido_bodega_id = serializers.IntegerField(
        required=False, min_value=1, allow_null=True
    )
    api_url = serializers.CharField(required=False, allow_blank=True, max_length=100)


class EcommerceConnectionSettingsSerializer(serializers.Serializer):
    sync_productos = serializers.BooleanField(required=False)
    sync_terceros = serializers.BooleanField(required=False)
    sync_transacciones = serializers.BooleanField(required=False)
    sync_schedule_enabled = serializers.BooleanField(required=False)
    sync_schedule_time = serializers.TimeField(required=False, allow_null=True)
    batch_limit = serializers.IntegerField(required=False, min_value=1, max_value=500)
    precio_numero = serializers.IntegerField(required=False, min_value=1, max_value=99)
    registrar_categorias_grupos = serializers.BooleanField(required=False)
    bodegas_stock_ids = serializers.CharField(
        required=False, allow_blank=True, max_length=500
    )
    pedido_tipo_documento_id = serializers.IntegerField(
        required=False, min_value=1, allow_null=True
    )
    pedido_bodega_id = serializers.IntegerField(
        required=False, min_value=1, allow_null=True
    )
    api_url = serializers.CharField(required=False, allow_blank=True, max_length=100)


class EcommerceErpApiUrlSerializer(serializers.Serializer):
    """Solo persistencia ``api_url`` en ``configuracion``."""

    api_url = serializers.CharField(required=True, allow_blank=True, max_length=100)
