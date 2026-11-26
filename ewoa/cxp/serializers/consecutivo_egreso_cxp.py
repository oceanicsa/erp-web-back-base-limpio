"""Serializador de consecutivo de comprobante egreso CxP."""

from rest_framework import serializers

from ewoa.cxp.models import ConsecutivoEgresoCxp


class ConsecutivoEgresoCxpSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)

    class Meta:
        model = ConsecutivoEgresoCxp
        fields = (
            "id",
            "bodega",
            "bodega_desc",
            "consecutivo",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
