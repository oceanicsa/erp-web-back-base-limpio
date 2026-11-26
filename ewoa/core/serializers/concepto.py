from rest_framework import serializers

from ewoa.core.models.concepto import Concepto


class ConceptoSerializer(serializers.ModelSerializer):
    """Serializador para el modelo Concepto."""

    class Meta:
        """Clase Meta para el serializador Concepto."""

        model = Concepto
        fields = ["id", "codigo", "descripcion"]
