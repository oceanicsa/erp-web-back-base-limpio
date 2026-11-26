# -*- coding: utf-8 -*-
"""Serializers — retención manual / reimputación (pasos 1–3)."""

from rest_framework import serializers


class DocumentoImpuestoLineaSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=["retefuente", "reteica"])
    base = serializers.DecimalField(
        max_digits=20, decimal_places=6, min_value=0, required=False, default=0
    )
    porcentaje = serializers.DecimalField(
        max_digits=10,
        decimal_places=6,
        min_value=0,
        max_value=100,
        required=False,
        default=0,
    )
    valor = serializers.DecimalField(max_digits=20, decimal_places=6, min_value=0)
    grupo = serializers.IntegerField(required=False, allow_null=True)
    gasto = serializers.IntegerField(required=False, allow_null=True)
    concepto_retencion = serializers.IntegerField(required=False, allow_null=True)
    origen = serializers.CharField(required=False, allow_blank=True, default="manual")
    es_declarante = serializers.BooleanField(required=False, default=False)

    def validate_porcentaje(self, value):
        if value is not None and value > 100:
            raise serializers.ValidationError(
                "El porcentaje de retención no puede ser mayor a 100%."
            )
        return value


class RetencionManualWriteSerializer(serializers.Serializer):
    tot_valor_retefuente = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        min_value=0,
        required=False,
        allow_null=True,
    )
    tot_valor_reteica = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        min_value=0,
        required=False,
        allow_null=True,
    )
    impuestos = DocumentoImpuestoLineaSerializer(
        many=True, required=False, allow_null=True
    )
    motivo = serializers.CharField(
        required=False, allow_blank=True, max_length=500, default=""
    )
    # Compat: el back siempre reimputa si hay CT; este campo se ignora.
    recalcular_asiento = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        # Paso 3 puede omitir body (usa cabecera actual); el view completa desde cabecera.
        return attrs
