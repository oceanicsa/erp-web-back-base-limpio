from decimal import Decimal

from rest_framework import serializers

from ewoa.nomina.models import DotacionEntrega


class DotacionSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.SerializerMethodField()

    class Meta:
        model = DotacionEntrega
        fields = (
            "id",
            "empleado",
            "empleado_nombre",
            "fecha",
            "descripcion",
            "valor",
            "activo",
        )
        read_only_fields = ("id", "empleado_nombre", "activo")

    def get_empleado_nombre(self, obj) -> str:
        empleado = obj.empleado
        return (empleado.nombre_completo or str(empleado)).strip()


# pylint: disable=abstract-method
class DotacionWriteSerializer(serializers.Serializer):
    empleado = serializers.IntegerField()
    fecha = serializers.DateField()
    descripcion = serializers.CharField(max_length=300, trim_whitespace=True)
    valor = serializers.DecimalField(max_digits=20, decimal_places=6)

    def validate_valor(self, value):
        if value is None or Decimal(value) <= 0:
            raise serializers.ValidationError("El valor debe ser mayor que cero.")
        return value
