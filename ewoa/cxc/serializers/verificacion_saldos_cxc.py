"""Serializers para auditoría de verificación de saldos CxC."""

from rest_framework import serializers

from ewoa.cxc.models.verificacion_saldo_cxc import CxcVerificacionSaldoEjecucion


class CxcVerificacionSaldoEjecucionSerializer(serializers.ModelSerializer):
    usuario = serializers.IntegerField(source="usuario_id", read_only=True)

    class Meta:
        model = CxcVerificacionSaldoEjecucion
        fields = (
            "id",
            "created_at",
            "usuario",
            "anio",
            "mes",
            "modo_corregir",
            "documentos_revisados",
            "documentos_corregidos",
            "filtros_documento_ids",
            "detalle",
            "detalle_registros_truncados",
            "detalle_cantidad_total",
        )
        read_only_fields = (
            "id",
            "created_at",
            "usuario",
            "anio",
            "mes",
            "modo_corregir",
            "documentos_revisados",
            "documentos_corregidos",
            "filtros_documento_ids",
            "detalle",
            "detalle_registros_truncados",
            "detalle_cantidad_total",
        )
