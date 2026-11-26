"""Serializers — cuentas bancarias / caja / cuentas contables."""

from rest_framework import serializers

from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)


class CuentaBancariaCajaCuentaContableSerializer(serializers.ModelSerializer):
    cuenta_bancaria_caja = serializers.IntegerField(
        source="cuenta_bancaria_caja_id",
        read_only=True,
    )
    cuenta_bancaria_caja_desc = serializers.CharField(read_only=True)
    banco_caja_desc = serializers.CharField(
        source="cuenta_bancaria_caja.banco_caja.descripcion",
        read_only=True,
    )
    numero_cuenta = serializers.CharField(
        source="cuenta_bancaria_caja.numero_cuenta",
        read_only=True,
    )
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_desc = serializers.CharField(read_only=True)

    class Meta:
        model = CuentaBancariaCajaCuentaContable
        fields = [
            "id",
            "cuenta_bancaria_caja",
            "cuenta_bancaria_caja_desc",
            "banco_caja_desc",
            "numero_cuenta",
            "cuenta_contable",
            "cuenta_contable_cuenta",
            "cuenta_contable_desc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
