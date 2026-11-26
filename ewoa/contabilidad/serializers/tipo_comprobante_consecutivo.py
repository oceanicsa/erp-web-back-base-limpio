"""Serializers — consecutivos tipo de comprobante."""

from rest_framework import serializers

from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)


class TipoComprobanteConsecutivoSerializer(serializers.ModelSerializer):
    """Salida (lectura)."""

    tipo_comprobante = serializers.IntegerField(
        source="tipo_comprobante_id",
        read_only=True,
    )
    tipo_comprobante_cod = serializers.CharField(
        source="tipo_comprobante.codigo",
        read_only=True,
    )
    tipo_comprobante_desc = serializers.CharField(
        source="tipo_comprobante.descripcion",
        read_only=True,
    )
    bodega = serializers.IntegerField(source="bodega_id", read_only=True)
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)

    class Meta:
        model = TipoComprobanteConsecutivo
        fields = [
            "id",
            "tipo_comprobante",
            "tipo_comprobante_cod",
            "tipo_comprobante_desc",
            "bodega",
            "bodega_desc",
            "consecutivo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class TipoComprobanteConsecutivoCreateSerializer(serializers.Serializer):
    """Entrada create; reglas de negocio en el servicio."""

    tipo_comprobante = serializers.IntegerField()
    bodega = serializers.IntegerField()
    consecutivo = serializers.IntegerField(min_value=0)


class TipoComprobanteConsecutivoUpdateSerializer(serializers.Serializer):
    """Entrada update (solo consecutivo)."""

    consecutivo = serializers.IntegerField(min_value=0)
