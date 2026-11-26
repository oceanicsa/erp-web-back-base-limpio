"""
Serializers para el modelo ProductoEtiqueta
"""

from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.inventory.models.productos import ProductoEtiqueta


class ProductoEtiquetaDisplaySerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return obj.etiqueta

    class Meta:
        model = ProductoEtiqueta
        fields = ["value", "display_name"]


class ProductoEtiquetaSerializer(serializers.ModelSerializer):
    """Serializer para crear y actualizar etiquetas de productos"""

    class Meta:
        model = ProductoEtiqueta
        fields = ["etiqueta"]

    def validate_etiqueta(self, value):
        """Validar el campo etiqueta"""
        if not value or not value.strip():
            raise serializers.ValidationError("La etiqueta no puede estar vacía")

        # Validar longitud máxima
        if len(value.strip()) > 50:
            raise serializers.ValidationError(
                "La etiqueta no puede tener más de 50 caracteres"
            )

        # Normalizar a mayúsculas
        return value.strip().upper()

    def validate(self, data):
        """Validación a nivel de objeto"""
        # Las validaciones específicas ya se manejan en validate_etiqueta
        return data


class ProductoEtiquetaReadSerializer(serializers.ModelSerializer):
    """Serializer para leer etiquetas de productos con información completa"""

    class Meta:
        model = ProductoEtiqueta
        fields = ["id", "etiqueta"]
        read_only_fields = ["id"]


class ProductoEtiquetaListSerializer(serializers.ModelSerializer):
    """Serializer para listar etiquetas de productos"""

    class Meta:
        model = ProductoEtiqueta
        fields = ["id", "etiqueta"]
        read_only_fields = ["id", "etiqueta"]


class ProductoEtiquetaSearchSerializer(serializers.Serializer):
    """Serializer para búsqueda de etiquetas"""

    search = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        help_text="Término de búsqueda para filtrar etiquetas",
    )

    def validate_search(self, value):
        """Validar término de búsqueda"""
        if value:
            return value.strip()
        return value
