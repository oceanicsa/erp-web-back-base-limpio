"""
Funciones para crear serializadores dinámicos.
"""

from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer


def create_display_serializer(model_class):

    class DynamicDisplaySerializer(BaseDisplaySerializer):
        class Meta(BaseDisplaySerializer.Meta):
            model = model_class

    return DynamicDisplaySerializer


def create_model_serializer(model_class, fields="__all__"):

    class DynamicModelSerializer(serializers.ModelSerializer):
        class Meta:
            model = model_class
            fields = fields

    return DynamicModelSerializer
