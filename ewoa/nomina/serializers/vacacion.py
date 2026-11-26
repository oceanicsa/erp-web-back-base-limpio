from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

_MENSAJE_ENTERO = {
    "required": _("Este dato es obligatorio."),
    "invalid": _("Indique un número entero."),
    "min_value": _("Indique al menos un día hábil."),
}
_MENSAJE_FECHA = {
    "required": _("Este dato es obligatorio."),
    "invalid": _("Indique una fecha válida."),
}


# pylint: disable=abstract-method
class DisfruteVacacionSerializer(serializers.Serializer):
    contrato_id = serializers.IntegerField(error_messages=_MENSAJE_ENTERO)
    inicio = serializers.DateField(error_messages=_MENSAJE_FECHA)
    dias_habiles = serializers.IntegerField(
        min_value=1,
        error_messages=_MENSAJE_ENTERO,
    )


# pylint: disable=abstract-method
class DineroVacacionSerializer(serializers.Serializer):
    contrato_id = serializers.IntegerField(error_messages=_MENSAJE_ENTERO)
    fecha = serializers.DateField(error_messages=_MENSAJE_FECHA)
    dias_habiles = serializers.IntegerField(
        min_value=1,
        error_messages=_MENSAJE_ENTERO,
    )


# pylint: disable=abstract-method
class AnularVacacionSerializer(serializers.Serializer):
    movimiento_id = serializers.IntegerField(
        min_value=1,
        error_messages={
            **_MENSAJE_ENTERO,
            "min_value": _("El movimiento no es válido."),
        },
    )
