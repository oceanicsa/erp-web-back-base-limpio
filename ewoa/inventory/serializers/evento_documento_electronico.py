"""
Serializers para eventos de documentos electrónicos DIAN.
"""

from rest_framework import serializers

from ewoa.inventory.constants.evento_documento_electronico_constants import (
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
    ACUSE_RECIBIDO,
    EVENTOS_REQUIEREN_TIPO_RECHAZO,
    RECIBO_BIEN,
    RECLAMO,
)
from ewoa.inventory.models.evento_documento_electronico import DianTipoRechazoEvento

EVENTOS_VALIDOS = [
    ACUSE_RECIBIDO,
    RECLAMO,
    RECIBO_BIEN,
    ACEPTACION_EXPRESA,
    ACEPTACION_TACITA,
]


class EventoItemSerializer(serializers.Serializer):
    """Valida un item de evento en el request."""

    tipo = serializers.IntegerField(required=True)
    tipo_rechazo = serializers.IntegerField(required=False, allow_null=True)

    def validate_tipo(self, value):
        if value not in EVENTOS_VALIDOS:
            raise serializers.ValidationError(
                f"tipo debe ser uno de: {EVENTOS_VALIDOS}"
            )
        return value

    def validate(self, attrs):
        tipo = attrs.get("tipo")
        tipo_rechazo = attrs.get("tipo_rechazo")

        # No permite tipo_rechazo si no es evento de rechazo
        if tipo not in EVENTOS_REQUIEREN_TIPO_RECHAZO and tipo_rechazo is not None:
            raise serializers.ValidationError(
                {"tipo_rechazo": "tipo_rechazo solo aplica al evento RECLAMO"}
            )

        if tipo in EVENTOS_REQUIEREN_TIPO_RECHAZO:
            if tipo_rechazo is None:
                raise serializers.ValidationError(
                    {"tipo_rechazo": "El evento RECLAMO requiere tipo_rechazo"}
                )
            # tipo_rechazo debe existir en tabla ttp_dian_tipo_rechazo_evento
            if not DianTipoRechazoEvento.objects.filter(
                id=tipo_rechazo, activo=True
            ).exists():
                raise serializers.ValidationError(
                    {
                        "tipo_rechazo": "tipo_rechazo no existe o no está activo en ttp_dian_tipo_rechazo_evento"
                    }
                )
        return attrs


class EventoDocElectronicoRequestSerializer(serializers.Serializer):
    """Valida el request para enviar eventos de documento electrónico."""

    eventos = serializers.ListField(
        child=EventoItemSerializer(),
        required=True,
        allow_empty=False,
    )
    usar_xml = serializers.BooleanField(
        required=False,
        default=False,
        help_text="Si es True, fuerza el uso de XML incluso si hay CUFE disponible",
    )
