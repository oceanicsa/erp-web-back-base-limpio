"""Serializers REST — activos fijos (tenant)."""

from rest_framework import serializers

from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.utils.s3_activos_fijos import get_activo_fijo_foto_presigned_url


class ActivoFijoSerializer(serializers.ModelSerializer):
    # Id + datos del «tipo» (= regla depreciación)
    tipo_activo_fijo = serializers.IntegerField(
        source="regla_depreciacion_id", read_only=True
    )
    regla_depreciacion = serializers.IntegerField(
        source="regla_depreciacion_id", read_only=True
    )
    tipo_activo_fijo_codigo = serializers.CharField(
        source="regla_depreciacion.codigo", read_only=True
    )
    tipo_activo_fijo_descripcion = serializers.CharField(
        source="regla_depreciacion.descripcion", read_only=True
    )
    tipo_activo_fijo_activo = serializers.BooleanField(
        source="regla_depreciacion.activo", read_only=True
    )
    tipo_activo_fijo_coeficiente = serializers.DecimalField(
        source="regla_depreciacion.coeficiente_anual",
        max_digits=9,
        decimal_places=6,
        read_only=True,
    )
    tipo_activo_fijo_vida_util = serializers.IntegerField(
        source="regla_depreciacion.vida_util_meses", read_only=True
    )
    valor_compra_sugerido = serializers.SerializerMethodField()
    tiene_compra = serializers.SerializerMethodField()
    tiene_depreciacion = serializers.SerializerMethodField()
    foto_url = serializers.SerializerMethodField()

    class Meta:
        model = ActivoFijo
        fields = [
            "id",
            "codigo",
            "descripcion",
            "regla_depreciacion",
            "tipo_activo_fijo",
            "tipo_activo_fijo_codigo",
            "tipo_activo_fijo_descripcion",
            "tipo_activo_fijo_activo",
            "tipo_activo_fijo_coeficiente",
            "tipo_activo_fijo_vida_util",
            "vida_util",
            "foto",
            "foto_url",
            "activo",
            "valor_compra_sugerido",
            "tiene_compra",
            "tiene_depreciacion",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
        ]
        read_only_fields = fields

    def get_foto_url(self, obj: ActivoFijo):
        """URL firmada cuando ``foto`` guarda la key S3."""
        return get_activo_fijo_foto_presigned_url(getattr(obj, "foto", None))

    def get_valor_compra_sugerido(self, obj: ActivoFijo):
        from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService

        valor = ActivoFijoService.valor_adquisicion_compra(obj)
        return str(valor) if valor is not None else None

    def get_tiene_compra(self, obj: ActivoFijo) -> bool:
        from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService

        return ActivoFijoService.tiene_movimientos_compra(obj)

    def get_tiene_depreciacion(self, obj: ActivoFijo) -> bool:
        from ewoa.contabilidad.models.activo_fijo_depreciacion import (
            ActivoFijoDepreciacion,
        )

        return ActivoFijoDepreciacion.objects.filter(activo_fijo_id=obj.id).exists()


class ActivoFijoWriteSerializer(serializers.Serializer):
    descripcion = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=255
    )
    # Preferido
    regla_depreciacion_id = serializers.IntegerField(required=False, allow_null=True)
    # Alias HU / front
    tipo_activo_fijo_id = serializers.IntegerField(required=False, allow_null=True)
    vida_util = serializers.IntegerField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False, allow_null=True)
    # Igual que productos: base64 en request; en BD queda key S3.
    foto = serializers.CharField(required=False, allow_null=True, allow_blank=True)
