"""
Serializers envío electrónico nómina.
"""

# pylint: disable=abstract-method

from rest_framework import serializers


class EnvioElectronicoPeriodoSerializer(serializers.Serializer):
    mes = serializers.IntegerField(min_value=1, max_value=12)
    anio = serializers.IntegerField(min_value=2000, max_value=2100)


class EnvioElectronicoEnviarSerializer(EnvioElectronicoPeriodoSerializer):
    encabezado_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
    )


class EnvioElectronicoDocumentoIdSerializer(serializers.Serializer):
    nomina_electronica_id = serializers.IntegerField(min_value=1)


class EnvioElectronicoPeticionIdSerializer(serializers.Serializer):
    peticion_id = serializers.IntegerField(min_value=1)
