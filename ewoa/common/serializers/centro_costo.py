from rest_framework import serializers

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.core.api.serializers import BaseDisplaySerializer


class CentroDeCostoSerializer(serializers.ModelSerializer):
    """Serializador para el modelo CentroDeCosto."""

    class Meta:
        """Clase Meta para el serializador CentroDeCosto."""

        model = CentroDeCosto
        fields = "__all__"


class CentroDeCostoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = CentroDeCosto
