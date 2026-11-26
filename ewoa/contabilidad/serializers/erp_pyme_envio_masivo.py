"""
Serializers envío masivo ERP Pyme.
"""

# pylint: disable=abstract-method

from rest_framework import serializers


class ErpPymeEnvioMasivoFiltrosSerializer(serializers.Serializer):
    fecha_desde = serializers.DateField(required=True)
    fecha_hasta = serializers.DateField(required=True)
    tipo_documento_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        required=True,
    )

    def validate(self, attrs):
        if attrs["fecha_hasta"] < attrs["fecha_desde"]:
            raise serializers.ValidationError(
                {"fecha_hasta": "Debe ser mayor o igual a fecha_desde."}
            )
        return attrs


class ErpPymeEnvioMasivoEjecutarSerializer(ErpPymeEnvioMasivoFiltrosSerializer):
    documento_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        required=True,
    )
