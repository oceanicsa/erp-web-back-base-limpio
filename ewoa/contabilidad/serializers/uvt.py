"""Serializers para UVT (solo lectura en tenant)."""

from rest_framework import serializers

from ewoa.contabilidad.models.uvt import Uvt


class UvtReadSerializer(serializers.ModelSerializer):
    valor = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        coerce_to_string=True,
    )

    class Meta:
        model = Uvt
        fields = ("id", "anio", "valor", "created_at", "updated_at")
        read_only_fields = fields
