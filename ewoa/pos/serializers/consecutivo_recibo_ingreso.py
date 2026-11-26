from rest_framework import serializers

from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso


class PosConsecutivoReciboIngresoReadSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.SerializerMethodField()

    class Meta:
        model = PosConsecutivoReciboIngreso
        fields = [
            "id",
            "bodega",
            "bodega_desc",
            "consecutivo",
            "created_at",
            "updated_at",
        ]

    def get_bodega_desc(self, obj: PosConsecutivoReciboIngreso) -> str:
        return obj.bodega.descripcion if obj.bodega_id else ""
