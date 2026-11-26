"""
Serializers para la API de subdominios
"""

# Imports no usados removidos: Dict, List, Optional

from rest_framework import serializers


class SubdominioSerializer(serializers.Serializer):
    """Serializer para información de un subdominio"""

    subdominio = serializers.CharField(max_length=63)
    full_domain = serializers.CharField(max_length=255)
    ip_destino = serializers.IPAddressField()
    ttl = serializers.IntegerField(min_value=0, max_value=2147483647)


class CrearSubdominioSerializer(serializers.Serializer):
    """Serializer para crear un subdominio"""

    subdominio = serializers.CharField(
        max_length=63, help_text="Nombre del subdominio (sin el dominio principal)"
    )
    ip_destino = serializers.IPAddressField(
        required=False,
        help_text="IP a la que apuntará el subdominio (opcional, usa la predeterminada)",
    )
    ttl = serializers.IntegerField(
        min_value=0,
        max_value=2147483647,
        default=300,
        required=False,
        help_text="Tiempo de vida del registro DNS en segundos",
    )


class ActualizarSubdominioSerializer(serializers.Serializer):
    """Serializer para actualizar un subdominio"""

    ip_destino = serializers.IPAddressField(help_text="Nueva IP de destino")
    ttl = serializers.IntegerField(
        min_value=0,
        max_value=2147483647,
        default=300,
        required=False,
        help_text="Tiempo de vida del registro DNS en segundos",
    )


class ListaSubdominiosResponseSerializer(serializers.Serializer):
    """Serializer para la respuesta de listar subdominios"""

    success = serializers.BooleanField()
    subdominios = SubdominioSerializer(many=True)
    total = serializers.IntegerField()


class OperacionResponseSerializer(serializers.Serializer):
    """Serializer para respuestas de operaciones"""

    success = serializers.BooleanField()
    message = serializers.CharField()
    subdominio = serializers.CharField(required=False)
    full_domain = serializers.CharField(required=False)
    ip_destino = serializers.IPAddressField(required=False)
    error = serializers.CharField(required=False)
