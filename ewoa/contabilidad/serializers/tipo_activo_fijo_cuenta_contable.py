"""Serializers — tipos de activo fijo / cuentas contables (HU-AF-05)."""

from rest_framework import serializers

from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)


class TipoActivoFijoCuentaContableSerializer(serializers.ModelSerializer):
    tipo_activo_fijo = serializers.IntegerField(
        source="tipo_activo_fijo_id",
        read_only=True,
    )
    tipo_activo_fijo_codigo = serializers.CharField(read_only=True)
    tipo_activo_fijo_desc = serializers.CharField(read_only=True)
    cuenta_contable_activo = serializers.IntegerField(
        source="cuenta_contable_activo_id",
        read_only=True,
    )
    cuenta_contable_activo_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_activo_desc = serializers.CharField(read_only=True)
    cuenta_contable_iva = serializers.IntegerField(
        source="cuenta_contable_iva_id",
        read_only=True,
    )
    cuenta_contable_iva_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_iva_desc = serializers.CharField(read_only=True)

    class Meta:
        model = TipoActivoFijoCuentaContable
        fields = [
            "id",
            "tipo_activo_fijo",
            "tipo_activo_fijo_codigo",
            "tipo_activo_fijo_desc",
            "cuenta_contable_activo",
            "cuenta_contable_activo_cuenta",
            "cuenta_contable_activo_desc",
            "cuenta_contable_iva",
            "cuenta_contable_iva_cuenta",
            "cuenta_contable_iva_desc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
