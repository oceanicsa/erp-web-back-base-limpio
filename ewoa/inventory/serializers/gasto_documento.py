"""
Serializers — líneas de gasto en FC (HU-02).
"""

from rest_framework import serializers

from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.utils.s3_gastos import get_gasto_foto_presigned_url


class GastoDocumentoSerializer(serializers.ModelSerializer):
    documento_id = serializers.IntegerField(source="documento.id", read_only=True)
    gasto_id = serializers.IntegerField(source="gasto.id", read_only=True)
    gasto_codigo = serializers.CharField(source="gasto.codigo", read_only=True)
    gasto_nombre = serializers.CharField(source="gasto.nombre", read_only=True)
    gasto_foto_url = serializers.SerializerMethodField()
    impuesto_iva_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = GastoDocumento
        fields = [
            "id",
            "documento_id",
            "gasto_id",
            "gasto_codigo",
            "gasto_nombre",
            "gasto_foto_url",
            "valor_base",
            "impuesto_iva_id",
            "porcentaje_iva",
            "valor_iva",
            "porcentaje_consumo",
            "valor_consumo",
            "porcentaje_icui",
            "valor_icui",
            "valor_ibua",
            "valor_total",
            "observacion",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "valor_iva",
            "valor_consumo",
            "valor_icui",
            "valor_total",
            "created_at",
            "updated_at",
        ]

    def get_gasto_foto_url(self, obj: GastoDocumento) -> str | None:
        gasto = getattr(obj, "gasto", None)
        if gasto is None:
            return None
        return get_gasto_foto_presigned_url(getattr(gasto, "foto", None))
