from rest_framework import serializers

from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.serializers.bodega import BodegaDisplaySerializer
from ewoa.inventory.serializers.tipo_documento import TipoDocumentoDisplaySerializer


class ResolucionesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resolucion
        fields = "__all__"
        extra_kwargs = {
            # En creación (encolar en Faclatam) la clave se obtiene de numbering-range; puede venir vacía
            "clave_tecnica": {"required": False, "allow_blank": True},
        }


class ResolucionesReadSerializer(serializers.ModelSerializer):
    tipo_documento = TipoDocumentoDisplaySerializer()
    bodega = BodegaDisplaySerializer()

    class Meta:
        model = Resolucion
        fields = "__all__"

    def get_tipo_documento(self, obj):
        return TipoDocumentoDisplaySerializer(obj.tipo_documento).data

    def get_bodega(self, obj):
        return BodegaDisplaySerializer(obj.bodega).data
