"""Serializers — generación información exógena."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers


class DianExogenaGenerarFormatoSerializer(serializers.Serializer):
    formato = serializers.IntegerField(help_text="Id del formato (FK).")
    anio = serializers.IntegerField(min_value=2000, max_value=2999)
    incluir_telefono_en_dir = serializers.BooleanField(required=False, default=False)
    cuantia_minina_uvts = serializers.DecimalField(
        max_digits=21,
        decimal_places=6,
        required=False,
        allow_null=True,
        min_value=Decimal("0"),
    )
    solo_terceros_empleado = serializers.BooleanField(required=False, default=False)
    cuenta_anticipo = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=30,
        help_text="Prefijo cuenta anticipo (requerido para formato 1647).",
    )


class DianExogenaGenerarTodosSerializer(serializers.Serializer):
    """Generación de todos los formatos implementados en un solo archivo Excel."""

    anio = serializers.IntegerField(min_value=2000, max_value=2999)
    incluir_telefono_en_dir = serializers.BooleanField(required=False, default=False)
    cuantia_minina_uvts = serializers.DecimalField(
        max_digits=21,
        decimal_places=6,
        required=False,
        allow_null=True,
        min_value=Decimal("0"),
        help_text="Si se indica, aplica a todos los formatos; si no, cada uno usa su UVT.",
    )
    solo_terceros_empleado = serializers.BooleanField(required=False, default=False)
    cuenta_anticipo = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=30,
        help_text="Prefijo cuenta anticipo (requerido si existe formato 1647 activo).",
    )
