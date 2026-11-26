"""Serializers — parametrización asiento depreciación."""

from rest_framework import serializers

from ewoa.contabilidad.models.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacion,
    ParametrizacionAsientoDepreciacionLinea,
)


class ParametrizacionAsientoDepreciacionLineaSerializer(serializers.ModelSerializer):
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id", read_only=True
    )
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable", read_only=True
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion", read_only=True
    )

    class Meta:
        model = ParametrizacionAsientoDepreciacionLinea
        fields = [
            "id",
            "orden",
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
            "naturaleza",
            "tipo_valor",
            "porcentaje",
        ]
        read_only_fields = fields


class ParametrizacionAsientoDepreciacionSerializer(serializers.ModelSerializer):
    tipo_activo_fijo = serializers.IntegerField(
        source="tipo_activo_fijo_id", read_only=True, allow_null=True
    )
    tipo_activo_fijo_codigo = serializers.CharField(
        source="tipo_activo_fijo.codigo", read_only=True, allow_null=True
    )
    tipo_activo_fijo_descripcion = serializers.CharField(
        source="tipo_activo_fijo.descripcion", read_only=True, allow_null=True
    )
    lineas = ParametrizacionAsientoDepreciacionLineaSerializer(
        many=True, read_only=True
    )

    class Meta:
        model = ParametrizacionAsientoDepreciacion
        fields = [
            "id",
            "nombre",
            "tipo_activo_fijo",
            "tipo_activo_fijo_codigo",
            "tipo_activo_fijo_descripcion",
            "activo",
            "lineas",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ParametrizacionAsientoDepreciacionWriteSerializer(serializers.Serializer):
    nombre = serializers.CharField(required=False, allow_blank=True, max_length=120)
    tipo_activo_fijo = serializers.IntegerField(required=False, allow_null=True)
    tipo_activo_fijo_id = serializers.IntegerField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False)
    lineas = serializers.ListField(required=False, allow_empty=True)
