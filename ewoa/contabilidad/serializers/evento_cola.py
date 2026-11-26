"""Serializers de eventos de cola contabilidad (F7)."""

from rest_framework import serializers

from ewoa.contabilidad.services.evento_cola_contabilidad_ia_service import (
    EventoColaContabilidadIaService,
)
from ewoa.contabilidad.services.evento_cola_referencia_service import (
    AYUDA_FILTROS_EVENTO_COLA,
    referencia_display,
)
from ewoa.core.models.evento_cola import EventoCola


class EventoColaContabilidadSerializer(serializers.ModelSerializer):
    estado_desc = serializers.CharField(source="get_estado_display", read_only=True)
    referencia_display = serializers.SerializerMethodField()
    correlation_id_ayuda = serializers.SerializerMethodField()
    contabilidad_ia = serializers.SerializerMethodField()

    def get_referencia_display(self, obj):
        return referencia_display(
            origen=getattr(obj, "origen", ""),
            referencia_id=getattr(obj, "referencia_id", None),
        )

    def get_correlation_id_ayuda(self, obj):
        return AYUDA_FILTROS_EVENTO_COLA["correlation_id"]["ayuda"]

    def get_contabilidad_ia(self, obj):
        ia_map = self.context.get("ia_map") or {}
        return ia_map.get(obj.pk) or EventoColaContabilidadIaService.vacio()

    class Meta:
        model = EventoCola
        fields = (
            "id",
            "dominio",
            "event_type",
            "tenant_id",
            "correlation_id",
            "correlation_id_ayuda",
            "stream",
            "payload",
            "origen",
            "referencia_id",
            "referencia_display",
            "estado",
            "estado_desc",
            "intentos",
            "redis_message_id",
            "ultimo_error",
            "publicado_en",
            "procesado_en",
            "created_at",
            "updated_at",
            "contabilidad_ia",
        )

        extra_kwargs = {
            "correlation_id": {
                "help_text": AYUDA_FILTROS_EVENTO_COLA["correlation_id"]["ayuda"],
            },
            "referencia_id": {
                "help_text": AYUDA_FILTROS_EVENTO_COLA["referencia_id"]["ayuda"],
            },
        }
