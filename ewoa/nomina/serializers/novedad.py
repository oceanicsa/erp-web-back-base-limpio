from rest_framework import serializers

from ewoa.nomina.models import NominaConcepto, NominaNovedad


class NominaNovedadSerializer(serializers.ModelSerializer):
    empleado_identificacion = serializers.CharField(
        source="empleado.identificacion",
        read_only=True,
    )
    empleado_nombre = serializers.CharField(
        source="empleado.nombre_completo",
        read_only=True,
    )
    concepto_codigo = serializers.CharField(
        source="concepto.codigo",
        read_only=True,
    )
    concepto_nombre = serializers.CharField(
        source="concepto.nombre",
        read_only=True,
    )

    class Meta:
        model = NominaNovedad
        fields = (
            "id",
            "empleado",
            "empleado_identificacion",
            "empleado_nombre",
            "concepto",
            "concepto_codigo",
            "concepto_nombre",
            "fecha_inicio",
            "fecha_fin",
            "cantidad",
            "valor",
            "valor_resuelto",
            "observacion",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "valor_resuelto",
            "created_at",
            "updated_at",
            "empleado_identificacion",
            "empleado_nombre",
            "concepto_codigo",
            "concepto_nombre",
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.concepto.tipo_valor != NominaConcepto.TipoValor.MANUAL:
            data["valor"] = None
        return data
