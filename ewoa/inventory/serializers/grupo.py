from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.grupo import Grupo, Subgrupo


class GrupoSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Grupo."""

    class Meta:
        """Clase Meta para el serializador Grupo."""

        model = Grupo
        fields = "__all__"


class GrupoReadSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Grupo."""

    class Meta:
        """Clase Meta para el serializador Grupo."""

        model = Grupo
        fields = ["id", "descripcion"]


class SubgrupoSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Subgrupo."""

    class Meta:
        """Clase Meta para el serializador Subgrupo."""

        model = Subgrupo
        fields = "__all__"


class SubgrupoReadSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Subgrupo."""

    grupo = GrupoReadSerializer()

    class Meta:
        """Clase Meta para el serializador Subgrupo."""

        model = Subgrupo
        fields = "__all__"

    def get_grupo(self, instance):
        return GrupoReadSerializer(instance.grupo).data


class SubgrupoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Subgrupo


class GrupoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Grupo
