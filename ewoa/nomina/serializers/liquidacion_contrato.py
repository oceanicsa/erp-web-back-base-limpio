from rest_framework import serializers

from ewoa.nomina.models import LiquidacionContrato


# pylint: disable=abstract-method
class LiquidacionContratoWriteSerializer(serializers.Serializer):
    empleado = serializers.IntegerField()
    fecha_retiro = serializers.DateField()
    retiro_motivo = serializers.IntegerField()
    liquidar_indemnizacion = serializers.BooleanField(required=False, default=False)


# pylint: disable=abstract-method
class LiquidacionContratoMotivoSerializer(serializers.Serializer):
    retiro_motivo = serializers.IntegerField()


class LiquidacionContratoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.SerializerMethodField()
    retiro_motivo_nombre = serializers.CharField(
        source="retiro_motivo.descripcion", read_only=True
    )
    estado_contrato = serializers.CharField(
        source="contrato.estado_contrato", read_only=True
    )
    total = serializers.SerializerMethodField()

    class Meta:
        model = LiquidacionContrato
        fields = [
            "id",
            "empleado",
            "empleado_nombre",
            "contrato",
            "fecha_retiro",
            "retiro_motivo",
            "retiro_motivo_nombre",
            "neto_pendiente",
            "provision_pagada",
            "liquidar_indemnizacion",
            "valor_indemnizacion",
            "total",
            "estado_contrato",
        ]

    def get_empleado_nombre(self, obj) -> str:
        return str(obj.empleado)

    def get_total(self, obj):
        return (
            obj.neto_pendiente + obj.provision_pagada + obj.valor_indemnizacion
        )
