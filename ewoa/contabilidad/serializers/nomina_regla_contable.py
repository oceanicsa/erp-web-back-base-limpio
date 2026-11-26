"""
Serializers — reglas contables de nómina.
"""

from rest_framework import serializers

from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable


class NominaReglaContableSerializer(serializers.ModelSerializer):
    centro_costo_desc = serializers.CharField(
        source="centro_costo.descripcion", read_only=True
    )
    cuenta_contable_codigo = serializers.CharField(
        source="cuenta_contable.cuenta_contable",
        read_only=True,
        allow_null=True,
    )
    cuenta_contable_descripcion = serializers.CharField(
        source="cuenta_contable.descripcion",
        read_only=True,
        allow_null=True,
    )
    configurado = serializers.BooleanField(read_only=True)

    class Meta:
        model = NominaReglaContable
        fields = (
            "id",
            "centro_costo",
            "centro_costo_desc",
            "bloque",
            "codigo_concepto",
            "nomina_concepto",
            "tipo_regla",
            "cuenta_contable",
            "cuenta_contable_codigo",
            "cuenta_contable_descripcion",
            "naturaleza",
            "tercero_modo",
            "activo",
            "configurado",
        )
