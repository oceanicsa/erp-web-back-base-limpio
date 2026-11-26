from rest_framework import serializers

from ewoa.common.serializers.centro_costo import CentroDeCostoDisplaySerializer
from ewoa.common.serializers.pais import CiudadDisplaySerializer
from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.bodega import Bodega


class BodegaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Bodega


class BodegaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bodega
        fields = "__all__"


class BodegaReadSerializer(serializers.ModelSerializer):
    ciudad = CiudadDisplaySerializer()
    centro_costo = CentroDeCostoDisplaySerializer()

    class Meta:
        model = Bodega
        fields = "__all__"
