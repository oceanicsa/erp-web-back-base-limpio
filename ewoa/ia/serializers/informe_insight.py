"""Serializers análisis IA sobre informes."""

from rest_framework import serializers

from ewoa.ia.models.conversacion import IaModuloActivo


class IaInformeAnalisisRequestSerializer(serializers.Serializer):
    informe_codigo = serializers.CharField(max_length=120)
    informe_titulo = serializers.CharField(max_length=255)
    modulo_activo = serializers.ChoiceField(
        choices=IaModuloActivo.choices,
        required=False,
        default=IaModuloActivo.REPORTES,
    )
    filtros = serializers.DictField(required=False, default=dict)
    filtros_resumen = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=2000
    )
    datos = serializers.DictField(required=False, default=dict)


class IaInformeInsightSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    informe_codigo = serializers.CharField()
    informe_titulo = serializers.CharField()
    filtros_resumen = serializers.CharField()
    retroalimentacion = serializers.CharField()
    acciones = serializers.ListField(child=serializers.CharField())
    resumen_corto = serializers.CharField()
    created_at = serializers.CharField(allow_null=True)
