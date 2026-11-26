"""
Serializers — contabilización masiva.
"""

# pylint: disable=abstract-method

from rest_framework import serializers


class ContabilizacionMasivaFiltrosSerializer(serializers.Serializer):
    fecha_desde = serializers.DateField(required=False, allow_null=True)
    fecha_hasta = serializers.DateField(required=False, allow_null=True)
    bodega_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
    )
    tipo_documento_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
    )
    numero_documento_desde = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
    )
    numero_documento_hasta = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
    )

    def validate(self, attrs):
        desde_f = attrs.get("fecha_desde")
        hasta_f = attrs.get("fecha_hasta")
        if desde_f and hasta_f and hasta_f < desde_f:
            raise serializers.ValidationError(
                {"fecha_hasta": "Debe ser mayor o igual a fecha_desde."}
            )
        num_desde = attrs.get("numero_documento_desde")
        num_hasta = attrs.get("numero_documento_hasta")
        tipo = attrs.get("tipo_documento_id")
        if (num_desde is not None or num_hasta is not None) and not tipo:
            raise serializers.ValidationError(
                {
                    "tipo_documento_id": (
                        "Requerido al filtrar por consecutivo de documento."
                    ),
                }
            )
        if num_desde is not None and num_hasta is not None and num_hasta < num_desde:
            raise serializers.ValidationError(
                {
                    "numero_documento_hasta": (
                        "Debe ser mayor o igual a numero_documento_desde."
                    ),
                }
            )
        return attrs


class ContabilizacionMasivaEjecutarSerializer(
    ContabilizacionMasivaFiltrosSerializer,
):
    incluir_pre_modulo = serializers.BooleanField(
        required=False,
        allow_null=True,
    )
    confirmar_exclusion_pre_modulo = serializers.BooleanField(
        required=False,
        default=False,
    )
