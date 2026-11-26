from rest_framework import serializers

from ewoa.inventory.models.forma_pago import MedioPagoDian
from ewoa.inventory.models.medio_pago import MedioDePago


class MedioDePagoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MedioDePago
        fields = ["id", "codigo", "descripcion", "activo", "contado"]


class MedioPagoDianSerializer(serializers.ModelSerializer):
    class Meta:
        model = MedioPagoDian
        fields = "__all__"
