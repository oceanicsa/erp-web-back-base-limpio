from rest_framework import serializers

from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.core.api.serializers import BaseDisplaySerializer


class PaisReadSerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = Pais


class CiudadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ciudad
        fields = "__all__"


class PaisSerializer(serializers.ModelSerializer):
    class Meta:
        model = Pais
        fields = "__all__"


class RegionSerializer(serializers.ModelSerializer):

    class Meta:
        model = Region
        fields = "__all__"


class RegionReadSerializer(serializers.ModelSerializer):
    pais = PaisReadSerializer()

    class Meta:
        model = Region
        fields = "__all__"


class RegionDisplaySerializer(BaseDisplaySerializer):

    class Meta(BaseDisplaySerializer.Meta):
        model = Region


class CiudadReadSerializer(serializers.ModelSerializer):
    region = RegionDisplaySerializer()

    class Meta:
        model = Ciudad
        fields = "__all__"


class CiudadDisplaySerializer(BaseDisplaySerializer):

    class Meta(BaseDisplaySerializer.Meta):
        model = Ciudad
