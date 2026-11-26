"""Serializers — generación de cierres contables."""

from rest_framework import serializers

from ewoa.contabilidad.models.cierre_contable_generacion import CierreContableGeneracion


class CierreContableGeneracionSerializer(serializers.ModelSerializer):
    cierre_contable = serializers.IntegerField(
        source="cierre_contable_id",
        read_only=True,
    )
    documento_tipo_comprobante = serializers.IntegerField(
        source="documento_ct.tipo_comprobante_id",
        read_only=True,
        allow_null=True,
    )
    documento_tipo_comprobante_cod = serializers.CharField(
        source="documento_ct.tipo_comprobante.codigo",
        read_only=True,
        allow_null=True,
    )
    documento_prefijo = serializers.CharField(
        source="documento_ct.prefijo",
        read_only=True,
        allow_null=True,
    )
    documento_numero = serializers.IntegerField(
        source="documento_ct.numero_documento",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = CierreContableGeneracion
        fields = [
            "id",
            "cierre_contable",
            "anio",
            "estado",
            "documento_ct",
            "documento_tipo_comprobante",
            "documento_tipo_comprobante_cod",
            "documento_prefijo",
            "documento_numero",
            "error_codigo",
            "error_mensaje",
            "procesado_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
