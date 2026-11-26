"""
Entrada PATCH /api/empresa/cobro-moneda/ (allowlist hacia admin internal).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from rest_framework import serializers


class DatosFacturacionExtranjeraInputSerializer(serializers.Serializer):
    razon_social_legal = serializers.CharField(max_length=250)
    pais_id = serializers.IntegerField()
    tipo_documento_adquirente = serializers.IntegerField()
    numero_identificacion_fiscal = serializers.CharField(max_length=64)
    direccion = serializers.CharField(max_length=300)
    ciudad = serializers.CharField(max_length=120)
    estado_provincia = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    codigo_postal = serializers.CharField(max_length=20)
    correo_facturacion = serializers.EmailField()


class EmpresaCobroMonedaPatchSerializer(serializers.Serializer):
    moneda_pago = serializers.ChoiceField(choices=["COP", "USD"], required=False)
    tipo_factura = serializers.ChoiceField(
        choices=["colombiana", "extranjera"], required=False
    )
    datos_extranjeros = DatosFacturacionExtranjeraInputSerializer(
        required=False, allow_null=True
    )
    aplica_desde = serializers.DateField(required=False, allow_null=True)
    confirmar_cambio = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "Se requiere al menos un campo para actualizar."
            )
        return attrs


def _json_safe_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _json_safe_value(v) for k, v in value.items()}
    return value


def payload_admin_desde_patch(serializer: EmpresaCobroMonedaPatchSerializer) -> dict:
    """
    Payload JSON-serializable hacia admin; no envía confirmar_cambio si el
    cliente no lo mandó (evita default False implícito).
    """
    initial = serializer.initial_data
    if hasattr(initial, "dict"):
        initial_keys = set(initial.keys())
    elif isinstance(initial, dict):
        initial_keys = set(initial.keys())
    else:
        initial_keys = set()

    payload: dict[str, Any] = {}
    for key, value in serializer.validated_data.items():
        if key == "confirmar_cambio" and "confirmar_cambio" not in initial_keys:
            continue
        payload[key] = _json_safe_value(value)
    return payload
