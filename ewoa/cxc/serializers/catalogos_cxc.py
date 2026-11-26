"""Serializers para consecutivos y catálogos CxC."""

from rest_framework import serializers

from ewoa.cxc.models import (
    BancoCaja,
    ConsecutivoNotaCreditoCxc,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
)


class ConsecutivoReciboCxcSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)

    class Meta:
        model = ConsecutivoReciboCxc
        fields = (
            "id",
            "bodega",
            "bodega_desc",
            "consecutivo",
            "created_at",
            "updated_at",
        )


class ConsecutivoNotaCreditoCxcSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)

    class Meta:
        model = ConsecutivoNotaCreditoCxc
        fields = (
            "id",
            "bodega",
            "bodega_desc",
            "consecutivo",
            "created_at",
            "updated_at",
        )


class BancoCajaSerializer(serializers.ModelSerializer):
    class Meta:
        model = BancoCaja
        fields = ("id", "descripcion", "activo", "created_at", "updated_at")


class CuentaBancariaCajaSerializer(serializers.ModelSerializer):
    banco = serializers.IntegerField(source="banco_caja_id", read_only=True)
    banco_desc = serializers.CharField(source="banco_caja.descripcion", read_only=True)
    banco_activo = serializers.BooleanField(source="banco_caja.activo", read_only=True)

    class Meta:
        model = CuentaBancariaCaja
        fields = (
            "id",
            "banco",
            "banco_desc",
            "banco_caja",
            "banco_activo",
            "numero_cuenta",
            "activo",
            "created_at",
            "updated_at",
        )
