from rest_framework import serializers

from ewoa.pos.models.bodega_secciones import PosSeccionMesa


class PosSeccionMesaReadSerializer(serializers.ModelSerializer):
    seccion = serializers.IntegerField(source="seccion_bodega_id")
    seccion_desc = serializers.SerializerMethodField()
    bodega = serializers.IntegerField(source="seccion_bodega.bodega_id")
    bodega_desc = serializers.SerializerMethodField()

    class Meta:
        model = PosSeccionMesa
        fields = [
            "id",
            "seccion",
            "seccion_desc",
            "bodega",
            "bodega_desc",
            "descripcion",
            "capacidad",
            "activo",
            "created_at",
            "updated_at",
        ]

    def get_seccion_desc(self, obj: PosSeccionMesa) -> str:
        return obj.seccion_bodega.descripcion if obj.seccion_bodega else ""

    def get_bodega_desc(self, obj: PosSeccionMesa) -> str:
        return (
            obj.seccion_bodega.bodega.descripcion
            if obj.seccion_bodega and obj.seccion_bodega.bodega
            else ""
        )
