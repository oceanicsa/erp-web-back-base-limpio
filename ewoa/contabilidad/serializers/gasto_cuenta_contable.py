"""
Serializers — gastos / cuentas contables (HU-04).
"""

from rest_framework import serializers

from ewoa.contabilidad.models.gasto_cuenta_contable import (
    EstadoConfiguracionGastoChoices,
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
    GastoImpuestoIbuaCuentaContable,
    GastoImpuestoIcuiCuentaContable,
)


class GastoCuentaContableSerializer(serializers.ModelSerializer):
    gasto = serializers.IntegerField(source="gasto_id", read_only=True)
    gasto_codigo = serializers.CharField(read_only=True)
    gasto_nombre = serializers.CharField(read_only=True)
    gasto_categoria_nombre = serializers.CharField(read_only=True)
    cuenta_contable_gasto = serializers.IntegerField(
        source="cuenta_contable_gasto_id",
        read_only=True,
    )
    cuenta_contable_gasto_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_gasto_desc = serializers.CharField(read_only=True)
    cuenta_contable_iva = serializers.IntegerField(
        source="cuenta_contable_iva_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_iva_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_iva_desc = serializers.CharField(read_only=True)
    cuenta_contable_contrapartida = serializers.IntegerField(
        source="cuenta_contable_contrapartida_id",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_contrapartida_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_contrapartida_desc = serializers.CharField(read_only=True)
    estado_configuracion = serializers.SerializerMethodField()
    tiene_regla = serializers.SerializerMethodField()

    class Meta:
        model = GastoCuentaContable
        fields = [
            "id",
            "gasto",
            "gasto_codigo",
            "gasto_nombre",
            "gasto_categoria_nombre",
            "cuenta_contable_gasto",
            "cuenta_contable_gasto_cuenta",
            "cuenta_contable_gasto_desc",
            "cuenta_contable_iva",
            "cuenta_contable_iva_cuenta",
            "cuenta_contable_iva_desc",
            "cuenta_contable_contrapartida",
            "cuenta_contable_contrapartida_cuenta",
            "cuenta_contable_contrapartida_desc",
            "tiene_regla",
            "estado_configuracion",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_tiene_regla(self, obj) -> bool:
        return (
            obj.cuenta_contable_gasto_id is not None
            and obj.cuenta_contable_contrapartida_id is not None
        )

    def get_estado_configuracion(self, obj) -> str:
        if self.get_tiene_regla(obj):
            return EstadoConfiguracionGastoChoices.CONFIGURADO
        return EstadoConfiguracionGastoChoices.PENDIENTE


class GastoCatalogoConfiguracionSerializer(  # pylint: disable=abstract-method
    serializers.Serializer,
):
    """
    Fila del catálogo con semáforo de configuración contable.
    """

    gasto_id = serializers.IntegerField()
    codigo = serializers.CharField()
    nombre = serializers.CharField()
    categoria_nombre = serializers.CharField()
    activo = serializers.BooleanField()
    tiene_regla = serializers.BooleanField()
    estado_configuracion = serializers.CharField()
    regla_id = serializers.IntegerField(allow_null=True)
    cuenta_contable_gasto = serializers.IntegerField(allow_null=True)
    cuenta_contable_gasto_cuenta = serializers.CharField(allow_null=True)
    cuenta_contable_gasto_desc = serializers.CharField(allow_null=True)
    cuenta_contable_iva = serializers.IntegerField(allow_null=True)
    cuenta_contable_iva_cuenta = serializers.CharField(allow_null=True)
    cuenta_contable_iva_desc = serializers.CharField(allow_null=True)
    cuenta_contable_contrapartida = serializers.IntegerField(allow_null=True)
    cuenta_contable_contrapartida_cuenta = serializers.CharField(allow_null=True)
    cuenta_contable_contrapartida_desc = serializers.CharField(allow_null=True)


class GastoImpuestoConsumoCuentaContableSerializer(serializers.ModelSerializer):
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cuenta = serializers.CharField(read_only=True)
    cuenta_contable_desc = serializers.CharField(read_only=True)

    class Meta:
        model = GastoImpuestoConsumoCuentaContable
        fields = [
            "id",
            "cuenta_contable",
            "cuenta_contable_cuenta",
            "cuenta_contable_desc",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class GastoImpuestoIcuiCuentaContableSerializer(
    GastoImpuestoConsumoCuentaContableSerializer
):
    class Meta(GastoImpuestoConsumoCuentaContableSerializer.Meta):
        model = GastoImpuestoIcuiCuentaContable


class GastoImpuestoIbuaCuentaContableSerializer(
    GastoImpuestoConsumoCuentaContableSerializer
):
    class Meta(GastoImpuestoConsumoCuentaContableSerializer.Meta):
        model = GastoImpuestoIbuaCuentaContable
