from rest_framework import serializers

from ewoa.common.models.domiciliario import Domiciliario
from ewoa.core.api.serializers import BaseDisplaySerializer


class DomiciliarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Domiciliario
        fields = "__all__"


class DomiciliarioDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Domiciliario
