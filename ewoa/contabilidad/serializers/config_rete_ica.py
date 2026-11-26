"""Serializers — config ReteICA (overrides gasto / tipo inventario)."""

from rest_framework import serializers


class ConfigReteIcaSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    tipo = serializers.CharField()
    tipo_desc = serializers.CharField(required=False, allow_blank=True)
    referencia_id = serializers.IntegerField()
    pct_ica = serializers.CharField()
    pct_ica_fraccion = serializers.CharField(required=False)
    created_at = serializers.DateTimeField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)
