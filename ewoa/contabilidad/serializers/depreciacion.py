"""Serializers REST — módulo depreciaciones (tenant)."""

from rest_framework import serializers

from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion


class ActivoFijoDepreciacionSerializer(serializers.ModelSerializer):
    """Lectura de activo fijo con códigos de regla y cuentas."""

    regla_codigo = serializers.CharField(
        source="regla_depreciacion.codigo", read_only=True
    )
    regla_descripcion = serializers.CharField(
        source="regla_depreciacion.descripcion", read_only=True
    )
    cuenta_gasto_cod = serializers.CharField(
        source="cuenta_gasto.cuenta_contable", read_only=True
    )
    cuenta_acumulada_cod = serializers.CharField(
        source="cuenta_acumulada.cuenta_contable", read_only=True
    )
    activo_fijo_descripcion = serializers.CharField(
        source="activo_fijo.descripcion", read_only=True, allow_null=True
    )

    class Meta:
        model = ActivoFijoDepreciacion
        fields = [
            "id",
            "activo_fijo_id",
            "activo_fijo_descripcion",
            "regla_depreciacion_id",
            "regla_codigo",
            "regla_descripcion",
            "descripcion",
            "fecha_adquisicion",
            "valor_inicial",
            "valor_residual",
            "vida_util_meses",
            "metodo_depreciacion",
            "cuenta_gasto_id",
            "cuenta_gasto_cod",
            "cuenta_acumulada_id",
            "cuenta_acumulada_cod",
            "valor_libros",
            "meses_depreciados",
            "estado",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ActivoFijoDepreciacionWriteSerializer(serializers.Serializer):
    """Body POST/PUT activos-fijos — validación de tipos en el servicio."""

    activo_fijo_id = serializers.IntegerField(required=False, allow_null=True)
    regla_depreciacion_id = serializers.IntegerField(required=False, allow_null=True)
    descripcion = serializers.CharField(required=False, allow_blank=True)
    fecha_adquisicion = serializers.CharField(required=False, allow_blank=True)
    valor_inicial = serializers.DecimalField(
        max_digits=21, decimal_places=6, required=False, allow_null=True
    )
    valor_residual = serializers.DecimalField(
        max_digits=21, decimal_places=6, required=False, allow_null=True
    )
    vida_util_meses = serializers.IntegerField(required=False, allow_null=True)
    metodo_depreciacion = serializers.IntegerField(required=False, allow_null=True)
    cuenta_gasto_id = serializers.IntegerField(required=False, allow_null=True)
    cuenta_acumulada_id = serializers.IntegerField(required=False, allow_null=True)


class DepreciacionPeriodoRequestSerializer(serializers.Serializer):
    """Body POST …/periodo/calcular|guardar|contabilizar/."""

    anio = serializers.IntegerField()
    mes = serializers.IntegerField()
    activo_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
    )


class DepreciacionContabilizarRequestSerializer(DepreciacionPeriodoRequestSerializer):
    """Campos adicionales para generar el asiento DP."""

    prefijo = serializers.CharField(max_length=5)
    dia = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=31
    )
    periodo_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
    )
    observaciones = serializers.CharField(
        required=False, allow_blank=True, max_length=250
    )


class DepreciacionProyectarSerializer(ActivoFijoDepreciacionWriteSerializer):
    """Body POST …/activos-fijos/proyectar/ — simula tabla sin guardar activo."""
