"""Serializers — definición de cierres contables."""

from rest_framework import serializers

from ewoa.contabilidad.models.cierre_contable import (
    CierreContable,
    CierreContableCuentaCerrar,
)


class CierreContableCuentaCerrarSerializer(serializers.ModelSerializer):
    cuenta_contable_cerrar = serializers.IntegerField(
        source="cuenta_contable_cerrar_id",
        read_only=True,
    )
    cuenta_contable_cerrar_cuenta = serializers.CharField(
        source="cuenta_contable_cerrar.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_cerrar_desc = serializers.CharField(
        source="cuenta_contable_cerrar.descripcion",
        read_only=True,
    )

    class Meta:
        model = CierreContableCuentaCerrar
        fields = [
            "cuenta_contable_cerrar",
            "cuenta_contable_cerrar_cuenta",
            "cuenta_contable_cerrar_desc",
        ]


class CierreContableSerializer(serializers.ModelSerializer):
    cuenta_contable_cierre = serializers.IntegerField(
        source="cuenta_de_cierre_id",
        read_only=True,
    )
    cuenta_contable_cierre_cuenta = serializers.CharField(
        source="cuenta_de_cierre.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_cierre_desc = serializers.CharField(
        source="cuenta_de_cierre.descripcion",
        read_only=True,
    )
    tercero_cierre = serializers.IntegerField(
        source="tercero_de_cierre_id",
        read_only=True,
        allow_null=True,
    )
    tercero_cierre_desc = serializers.CharField(
        source="tercero_de_cierre.descripcion",
        read_only=True,
        allow_null=True,
    )
    centro_costo_cierre = serializers.IntegerField(
        source="centro_costo_de_cierre_id",
        read_only=True,
        allow_null=True,
    )
    centro_costo_cierre_desc = serializers.CharField(
        source="centro_costo_de_cierre.descripcion",
        read_only=True,
        allow_null=True,
    )
    tipo_comprobante_cierre = serializers.IntegerField(
        source="tipo_comprobante_id",
        read_only=True,
        allow_null=True,
    )
    tipo_comprobante_cierre_cod = serializers.CharField(
        source="tipo_comprobante.codigo",
        read_only=True,
        allow_null=True,
    )
    tipo_comprobante_cierre_desc = serializers.CharField(
        source="tipo_comprobante.descripcion",
        read_only=True,
        allow_null=True,
    )
    cuentas_contables_cerrar = CierreContableCuentaCerrarSerializer(
        source="cuentas_cerrar",
        many=True,
        read_only=True,
    )

    class Meta:
        model = CierreContable
        fields = [
            "id",
            "descripcion",
            "cuenta_contable_cierre",
            "cuenta_contable_cierre_cuenta",
            "cuenta_contable_cierre_desc",
            "tercero_cierre",
            "tercero_cierre_desc",
            "centro_costo_cierre",
            "centro_costo_cierre_desc",
            "tipo_comprobante_cierre",
            "tipo_comprobante_cierre_cod",
            "tipo_comprobante_cierre_desc",
            "activo",
            "created_at",
            "updated_at",
            "cuentas_contables_cerrar",
        ]
        read_only_fields = fields
