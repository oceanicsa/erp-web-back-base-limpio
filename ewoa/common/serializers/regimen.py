from rest_framework import serializers

from ewoa.common.models.regimen import Regimen
from ewoa.core.api.serializers import BaseDisplaySerializer


class RegimenSerializer(serializers.ModelSerializer):
    class Meta:
        model = Regimen
        fields = "__all__"


class RegimenDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Regimen
