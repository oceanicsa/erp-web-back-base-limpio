from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.core.models.condicion_pago import CondicionPago


class CondicionPagoSerializer(serializers.ModelSerializer):
    class Meta:
        model = CondicionPago
        fields = "__all__"


class CondicionPagoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = CondicionPago
