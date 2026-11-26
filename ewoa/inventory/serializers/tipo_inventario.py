from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.tipo_inventario import TipoDeInventario


class TipoDeInventarioSerializer(serializers.ModelSerializer):
    concepto_compra_desc = serializers.CharField(read_only=True)

    class Meta:
        """Clase Meta para el serializador TipoDeInventario."""

        model = TipoDeInventario
        fields = "__all__"


class TipoDeInventarioDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = TipoDeInventario
