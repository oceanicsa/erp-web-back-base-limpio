"""Serializers — cuenta concepto información exógena DIAN (tenant ERP)."""

from rest_framework import serializers

from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable


class DianExogenaCuentaContableSerializer(serializers.ModelSerializer):
    concepto = serializers.IntegerField(source="concepto_id", read_only=True)
    concepto_desc = serializers.CharField(source="concepto.descripcion", read_only=True)
    cuenta_contable = serializers.IntegerField(
        source="cuenta_contable_id",
        read_only=True,
    )
    cuenta_contable_cod = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
    )
    cuenta_contable_desc = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
    )

    class Meta:
        model = DianExogenaCuentaContable
        fields = (
            "id",
            "concepto",
            "concepto_desc",
            "cuenta_contable",
            "cuenta_contable_cod",
            "cuenta_contable_desc",
            "columna_destino",
            "modo_calculo_valor",
        )
        read_only_fields = fields
