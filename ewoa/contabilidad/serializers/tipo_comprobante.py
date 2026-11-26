"""Serializers — tipos de comprobante (normalización de tipos; reglas en el servicio)."""

from rest_framework import serializers

from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante


class TipoComprobanteSerializer(serializers.ModelSerializer):
    clase = serializers.IntegerField(source="clase_documento")
    clase_desc = serializers.CharField(read_only=True)
    tipo_de_documento_clase = serializers.IntegerField(
        source="tipo_de_documento.clase_documento",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = TipoComprobante
        fields = [
            "id",
            "codigo",
            "descripcion",
            "clase",
            "clase_desc",
            "tipo_de_documento",
            "tipo_de_documento_clase",
            "activo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "clase_desc",
            "tipo_de_documento",
            "tipo_de_documento_clase",
            "created_at",
            "updated_at",
        ]


class TipoComprobanteCreateSerializer(serializers.Serializer):
    """Solo normaliza entrada; TipoComprobanteService valida reglas y códigos de error."""

    codigo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    descripcion = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    clase = serializers.IntegerField(required=False, allow_null=True)


class TipoComprobanteUpdateSerializer(serializers.Serializer):
    codigo = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    descripcion = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    clase = serializers.IntegerField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False)
