from rest_framework import serializers

from ewoa.pos.models.bodega_secciones import PosSeccionBodega


class PosSeccionBodegaReadSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.SerializerMethodField()

    class Meta:
        model = PosSeccionBodega
        fields = [
            "id",
            "bodega",
            "bodega_desc",
            "descripcion",
            "ubicacion",
            "capacidad_mesas",
            "prefijo",
            "activo",
            "created_at",
            "updated_at",
        ]

    def get_bodega_desc(self, obj: PosSeccionBodega) -> str:
        return obj.bodega.descripcion if obj.bodega else ""
