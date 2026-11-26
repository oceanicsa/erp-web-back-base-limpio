"""Serializers — contabilización automática."""

from rest_framework import serializers

from ewoa.contabilidad.models.contabilizacion_automatica import (
    ContabilizacionAutomatica,
)


class ContabilizacionAutomaticaSerializer(serializers.ModelSerializer):
    tipo_comprobante_desc = serializers.CharField(
        source="tipo_comprobante.descripcion",
        read_only=True,
    )
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)
    bodega_prefijo = serializers.CharField(source="bodega.prefijo", read_only=True)
    tercero_desc = serializers.CharField(source="tercero.descripcion", read_only=True)

    class Meta:
        model = ContabilizacionAutomatica
        fields = [
            "id",
            "concepto",
            "tipo_comprobante",
            "tipo_comprobante_desc",
            "bodega",
            "bodega_desc",
            "bodega_prefijo",
            "tercero",
            "tercero_desc",
            "observaciones",
            "activo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "tipo_comprobante_desc",
            "bodega_desc",
            "bodega_prefijo",
            "tercero_desc",
            "created_at",
            "updated_at",
        ]

    def validate_concepto(self, value: str) -> str:
        concepto = (value or "").strip()
        if not concepto:
            raise serializers.ValidationError("El concepto no puede estar vacío.")
        qs = ContabilizacionAutomatica.objects.filter(
            concepto__iexact=concepto,
            activo=True,
        )
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                f"Ya existe una parametrización activa para el concepto '{concepto}'."
            )
        return concepto
