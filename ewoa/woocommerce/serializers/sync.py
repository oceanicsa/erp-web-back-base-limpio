"""Serializers de sincronización WooCommerce."""

from rest_framework import serializers

from ewoa.woocommerce.models.sync_log import WooCommerceSyncLog


class ProductoEnvioItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    ecommerce_mostrar = serializers.ChoiceField(
        choices=[1, 2],
        help_text="1=publicar en tienda, 2=borrador en WooCommerce.",
    )


class ProductoEnvioMarcadoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    codigo = serializers.CharField()
    descripcion = serializers.CharField()
    referencia = serializers.CharField(allow_null=True, required=False)
    ecommerce_mostrar = serializers.ChoiceField(choices=[1, 2])


class WooCommerceProductSyncSerializer(serializers.Serializer):
    filtros = serializers.DictField(required=False, default=dict)


class WooCommerceProductosEnvioSerializer(serializers.Serializer):
    items = ProductoEnvioItemSerializer(many=True, allow_empty=False, max_length=500)


class WooCommerceImageSyncSerializer(serializers.Serializer):
    codigos = serializers.ListField(
        child=serializers.CharField(max_length=100),
        allow_empty=False,
        help_text="Lista de códigos de producto (SKU ERP).",
    )


class WooCommerceSyncLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = WooCommerceSyncLog
        fields = (
            "id",
            "operacion",
            "estado",
            "parametros",
            "respuesta",
            "error_mensaje",
            "duracion_ms",
            "usuario_username",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
