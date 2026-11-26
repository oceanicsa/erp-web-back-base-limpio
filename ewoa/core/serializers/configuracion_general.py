from rest_framework import serializers

from ewoa.common.serializers.pais import PaisReadSerializer
from ewoa.core.errors.errores_configuracion_general import (
    ConfiguracionGeneralIntegerOutOfRangeError,
)
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    DenominacionesEfectivo,
)

# Rango válido para IntegerField en PostgreSQL (32 bits)
INTEGER_MIN = -2147483648
INTEGER_MAX = 2147483647


class ConfiguracionGeneralSerializer(serializers.ModelSerializer):
    """Serializador para el modelo ConfiguracionGeneral."""

    class Meta:
        """Clase Meta para el serializador ConfiguracionGeneral."""

        model = ConfiguracionGeneral
        fields = [
            "id",
            "configuracion",
            "valor_texto",
            "valor_numero",
            "valor_booleano",
        ]

    def validate_valor_numero(self, value):
        """
        Validar que el valor numérico esté dentro del rango permitido para IntegerField.
        """
        if value is not None:
            if value < INTEGER_MIN or value > INTEGER_MAX:
                raise ConfiguracionGeneralIntegerOutOfRangeError(
                    configuracion=(
                        getattr(self.instance, "configuracion", None)
                        if self.instance
                        else None
                    ),
                    valor=value,
                )
        return value


class DenominacionesEfectivoSerializer(serializers.ModelSerializer):
    pais = PaisReadSerializer(read_only=True)
    pais_uuid = serializers.UUIDField(source="pais.uuid", read_only=True)

    class Meta:
        model = DenominacionesEfectivo
        fields = ["id", "denominaciones", "pais", "pais_uuid"]
