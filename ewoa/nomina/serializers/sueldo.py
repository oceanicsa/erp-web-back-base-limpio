from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.nomina.models import SueldoEmpleado


class SueldoEmpleadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = SueldoEmpleado
        fields = "__all__"
        read_only_fields = ("created_at", "updated_at")


class SueldoEmpleadoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = SueldoEmpleado


class AumentoMasivoSerializer(serializers.Serializer):
    contrato_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    porcentaje = serializers.DecimalField(
        max_digits=8,
        decimal_places=4,
        required=False,
        allow_null=True,
    )
    monto = serializers.DecimalField(
        max_digits=18,
        decimal_places=2,
        required=False,
        allow_null=True,
    )
    fecha = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        porcentaje = attrs.get("porcentaje")
        monto = attrs.get("monto")
        if (porcentaje is None) == (monto is None):
            raise serializers.ValidationError(
                {"porcentaje": "Debe enviar porcentaje o monto, no ambos."}
            )
        return attrs
