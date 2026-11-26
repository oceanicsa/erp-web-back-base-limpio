"""Serializers — formato información exógena DIAN (tenant ERP)."""

from rest_framework import serializers

from ewoa.contabilidad.models.dian_exogena import DianExogenaFormato
from ewoa.contabilidad.utils.exogena_formato_utils import (
    calcular_cuantia_minima_pesos,
    resolve_db_alias,
)


class DianExogenaFormatoSerializer(serializers.ModelSerializer):
    cuantia_minina_uvts = serializers.DecimalField(
        source="cuantia_minima_uvts",
        max_digits=21,
        decimal_places=6,
        read_only=True,
    )
    cuantia_minina_pesos = serializers.SerializerMethodField()

    class Meta:
        model = DianExogenaFormato
        fields = (
            "id",
            "formato",
            "descripcion",
            "version",
            "cuantia_minina_pesos",
            "cuantia_minina_uvts",
            "activo",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_cuantia_minina_pesos(self, obj: DianExogenaFormato) -> str:
        pesos = calcular_cuantia_minima_pesos(
            obj.cuantia_minima_uvts,
            using=resolve_db_alias(obj),
        )
        return format(pesos, "f")
