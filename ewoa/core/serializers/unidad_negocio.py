from rest_framework import serializers

from ewoa.core.models.unidad_negocio import UnidadDeNegocio


class UnidadDeNegocioSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnidadDeNegocio
        fields = ["id", "codigo", "descripcion"]
