from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.core.models.unidad_medida import UnidadDeMedida, UnidadDeMedidaDian


class UnidadDeMedidaDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = UnidadDeMedida


class UnidadDeMedidaDianDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = UnidadDeMedidaDian


class UnidadDeMedidaSerializer(serializers.ModelSerializer):
    """Serializador para el modelo UnidadDeMedida."""

    class Meta:
        """Clase Meta para el serializador UnidadDeMedida."""

        model = UnidadDeMedida
        fields = "__all__"


class UnidadDeMedidaReadSerializer(UnidadDeMedidaSerializer):
    dian_unidad = UnidadDeMedidaDianDisplaySerializer()

    class Meta:
        model = UnidadDeMedida
        fields = "__all__"


class UnidadDeMedidaDianSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnidadDeMedidaDian
        fields = "__all__"
