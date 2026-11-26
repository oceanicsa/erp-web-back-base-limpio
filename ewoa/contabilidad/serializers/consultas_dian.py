"""
Serializers para Consultas DIAN.

Validan el body de cada endpoint. Los errores de validación se
traducen a ConsultasDianDatoRequeridoError / ConsultasDianDatosInvalidosError
en el servicio de orquestación.
"""

from __future__ import annotations

from rest_framework import serializers

from ewoa.contabilidad.constants.consultas_dian import (
    ESTADOS_RECIBO_PAGO_DISPLAY,
    FORMULARIOS_PERMITIDOS,
)


class _EnviarPorCorreoMixin(serializers.Serializer):
    """Campo opcional compartido por todos los endpoints."""

    enviar_por_correo = serializers.BooleanField(default=False, required=False)
    correo_electronico = serializers.EmailField(
        max_length=254,
        required=False,
        allow_blank=True,
    )


class ConsultasDianConfigSerializer(serializers.Serializer):
    """PATCH /consultas-dian/config/ — actualizar credenciales."""

    cedula_representante = serializers.CharField(max_length=30)
    nit_tercero = serializers.CharField(max_length=20, required=False, allow_blank=True)
    correo_electronico = serializers.EmailField(
        max_length=254, required=False, allow_blank=True
    )
    contrasena = serializers.CharField(
        max_length=200,
        write_only=True,
        allow_blank=True,
        required=False,
    )
    enviar_por_correo = serializers.BooleanField(default=False, required=False)


class ConsultasDianRutSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/rut/ — sin campos extra."""


class ConsultasDianFormulariosSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/formularios/"""

    formulario = serializers.IntegerField()
    ano = serializers.IntegerField(min_value=2000, max_value=2100)
    periodo = serializers.IntegerField(
        min_value=0,
        help_text="0 = anual. Otros valores: número de periodo DIAN.",
    )

    def validate_formulario(self, value: int) -> int:
        if value not in FORMULARIOS_PERMITIDOS:
            raise serializers.ValidationError(
                f"Formulario {value} no válido. Use: {sorted(FORMULARIOS_PERMITIDOS)}."
            )
        return value


class ConsultasDianReciboPagoSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/recibopago/"""

    ano = serializers.IntegerField(min_value=2000, max_value=2100)
    periodo = serializers.CharField(
        max_length=2,
        help_text="Mes del periodo (ej. '01', '09', '12').",
    )
    estado = serializers.ChoiceField(choices=ESTADOS_RECIBO_PAGO_DISPLAY)


class ConsultasDianRentaSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/renta/"""

    ano = serializers.IntegerField(min_value=2000, max_value=2100)


class ConsultasDianObligacionesSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/obligaciones/ — sin campos extra."""


class ConsultasDianVencimientosSerializer(_EnviarPorCorreoMixin):
    """POST /consultas-dian/vencimientos/ — sin campos extra."""
