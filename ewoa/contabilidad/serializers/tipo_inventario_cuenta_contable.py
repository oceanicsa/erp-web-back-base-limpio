"""
Serializers — tipos inventario / cuentas contables.
"""

from rest_framework import serializers

from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIncCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)


class TipoInventarioTarifaIvaCuentaContableSerializer(serializers.ModelSerializer):
    tarifa_iva = serializers.IntegerField(source="tarifa_iva_id", read_only=True)
    tarifa_iva_desc = serializers.CharField(read_only=True)
    cuenta_contable_iva = serializers.IntegerField(
        source="cuenta_contable_iva_id",
        read_only=True,
    )
    cuenta_contable_iva_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_iva_desc = serializers.CharField(read_only=True)
    cuenta_contable_proceso = serializers.IntegerField(
        source="cuenta_contable_proceso_id",
        read_only=True,
    )
    cuenta_contable_proceso_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_proceso_desc = serializers.CharField(read_only=True)
    cuenta_contable_inventario = serializers.IntegerField(
        source="cuenta_contable_inventario_id",
        read_only=True,
    )
    cuenta_contable_inventario_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_inventario_desc = serializers.CharField(read_only=True)
    cuenta_contable_costo = serializers.IntegerField(
        source="cuenta_contable_costo_id",
        read_only=True,
    )
    cuenta_contable_costo_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_costo_desc = serializers.CharField(read_only=True)
    cuenta_contable_devoluciones = serializers.IntegerField(
        source="cuenta_contable_devoluciones_id",
        read_only=True,
    )
    cuenta_contable_devoluciones_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_devoluciones_desc = serializers.CharField(read_only=True)

    class Meta:
        model = TipoInventarioTarifaIvaCuentaContable
        fields = [
            "tarifa_iva",
            "tarifa_iva_desc",
            "cuenta_contable_iva",
            "cuenta_contable_iva_cuenta",
            "cuenta_contable_iva_desc",
            "cuenta_contable_proceso",
            "cuenta_contable_proceso_cuenta",
            "cuenta_contable_proceso_desc",
            "cuenta_contable_inventario",
            "cuenta_contable_inventario_cuenta",
            "cuenta_contable_inventario_desc",
            "cuenta_contable_costo",
            "cuenta_contable_costo_cuenta",
            "cuenta_contable_costo_desc",
            "cuenta_contable_devoluciones",
            "cuenta_contable_devoluciones_cuenta",
            "cuenta_contable_devoluciones_desc",
        ]
        read_only_fields = fields


class TipoInventarioTarifaIncCuentaContableSerializer(serializers.ModelSerializer):
    tarifa_inc = serializers.IntegerField(source="tarifa_inc_id", read_only=True)
    tarifa_inc_desc = serializers.CharField(read_only=True)
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_desc = serializers.CharField(read_only=True)

    class Meta:
        model = TipoInventarioTarifaIncCuentaContable
        fields = [
            "tarifa_inc",
            "tarifa_inc_desc",
            "cuenta_contable",
            "cuenta_contable_cuenta",
            "cuenta_contable_desc",
        ]
        read_only_fields = fields


class TipoInventarioCuentaContableSerializer(serializers.ModelSerializer):
    tipo_inventario = serializers.IntegerField(
        source="tipo_inventario_id",
        read_only=True,
    )
    tipo_inventario_desc = serializers.CharField(read_only=True)
    clase_documento_desc = serializers.CharField(read_only=True)
    cuenta_contable_proceso = serializers.IntegerField(
        source="cuenta_contable_proceso_id",
        read_only=True,
    )
    cuenta_contable_proceso_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_proceso_desc = serializers.CharField(read_only=True)
    cuenta_contable_devoluciones_descuentos = serializers.IntegerField(
        source="cuenta_contable_devoluciones_descuentos_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_devoluciones_descuentos_cuenta = serializers.CharField(
        read_only=True
    )
    cuenta_contable_devoluciones_descuentos_desc = serializers.CharField(read_only=True)
    cuenta_contable_descuentos = serializers.IntegerField(
        source="cuenta_contable_descuentos_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_descuentos_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_descuentos_desc = serializers.CharField(read_only=True)
    cuenta_contable_ibua = serializers.IntegerField(
        source="cuenta_contable_ibua_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_ibua_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_ibua_desc = serializers.CharField(read_only=True)
    cuenta_contable_icui = serializers.IntegerField(
        source="cuenta_contable_icui_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_icui_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_icui_desc = serializers.CharField(read_only=True)
    cuenta_contable_licor = serializers.IntegerField(
        source="cuenta_contable_licor_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_licor_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_licor_desc = serializers.CharField(read_only=True)
    cuenta_contable_cigarrillo = serializers.IntegerField(
        source="cuenta_contable_cigarrillo_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_cigarrillo_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_cigarrillo_desc = serializers.CharField(read_only=True)
    tarifas_iva = TipoInventarioTarifaIvaCuentaContableSerializer(
        many=True,
        read_only=True,
    )
    tarifas_inc = TipoInventarioTarifaIncCuentaContableSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = TipoInventarioCuentaContable
        fields = [
            "id",
            "tipo_inventario",
            "tipo_inventario_desc",
            "clase_documento",
            "clase_documento_desc",
            "cuenta_contable_proceso",
            "cuenta_contable_proceso_cuenta",
            "cuenta_contable_proceso_desc",
            "cuenta_contable_devoluciones_descuentos",
            "cuenta_contable_devoluciones_descuentos_cuenta",
            "cuenta_contable_devoluciones_descuentos_desc",
            "cuenta_contable_descuentos",
            "cuenta_contable_descuentos_cuenta",
            "cuenta_contable_descuentos_desc",
            "cuenta_contable_ibua",
            "cuenta_contable_ibua_cuenta",
            "cuenta_contable_ibua_desc",
            "cuenta_contable_icui",
            "cuenta_contable_icui_cuenta",
            "cuenta_contable_icui_desc",
            "cuenta_contable_licor",
            "cuenta_contable_licor_cuenta",
            "cuenta_contable_licor_desc",
            "cuenta_contable_cigarrillo",
            "cuenta_contable_cigarrillo_cuenta",
            "cuenta_contable_cigarrillo_desc",
            "tarifas_iva",
            "tarifas_inc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
