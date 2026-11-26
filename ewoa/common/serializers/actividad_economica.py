from rest_framework import serializers

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.core.api.serializers import BaseDisplaySerializer


class ActividadEconomicaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActividadEconomica
        fields = "__all__"


class ActividadEconomicaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = ActividadEconomica
