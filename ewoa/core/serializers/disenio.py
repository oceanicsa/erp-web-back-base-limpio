from rest_framework import serializers

from ewoa.core.models.disenio import Disenio


class DisenioSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Disenio."""

    class Meta:
        """Clase Meta para el serializador Disenio."""

        model = Disenio
        fields = ["id", "codigo", "descripcion"]
