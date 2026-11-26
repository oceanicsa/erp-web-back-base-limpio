"""Serializers — tipos de activo (reglas depreciación) tenant."""

from rest_framework import serializers

from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)


class ReglaDepreciacionActivoFijoSerializer(serializers.ModelSerializer):
    """Respuesta catálogo: es el «tipo de activo» de negocio."""

    vida_util = serializers.IntegerField(source="vida_util_meses", read_only=True)
    coeficiente = serializers.DecimalField(
        source="coeficiente_anual",
        max_digits=9,
        decimal_places=6,
        read_only=True,
    )

    class Meta:
        model = ReglaDepreciacionActivoFijo
        fields = [
            "id",
            "uuid",
            "codigo",
            "descripcion",
            "activo",
            "vida_util_meses",
            "vida_util",
            "coeficiente_anual",
            "coeficiente",
            "permite_lineal",
            "permite_saldos_decrecientes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ReglaDepreciacionActivoFijoCreateSerializer(serializers.Serializer):
    """Payload create (uso admin / legado; tenant es solo lectura)."""

    codigo = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    descripcion = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
    )
    activo = serializers.BooleanField(required=False, allow_null=True)
    vida_util_meses = serializers.IntegerField(required=False, allow_null=True)
    coeficiente_anual = serializers.DecimalField(
        max_digits=9,
        decimal_places=6,
        required=False,
        allow_null=True,
    )
    permite_lineal = serializers.BooleanField(required=False, allow_null=True)
    permite_saldos_decrecientes = serializers.BooleanField(
        required=False,
        allow_null=True,
    )


class ReglaDepreciacionActivoFijoUpdateSerializer(
    ReglaDepreciacionActivoFijoCreateSerializer
):
    pass
