from rest_framework import serializers

RESPUESTA_MAX_LENGTH = 2000


class PropositoMarcarVistoSerializer(serializers.Serializer):
    entrega_id = serializers.IntegerField(min_value=1)


class PropositoGuardarRespuestaSerializer(serializers.Serializer):
    entrega_id = serializers.IntegerField(min_value=1)
    respuesta = serializers.CharField(
        allow_blank=True,
        max_length=RESPUESTA_MAX_LENGTH,
        default="",
    )
