from decimal import Decimal

from django.db.models import Count, Q, Sum
from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.nomina.models import (
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
)


class LiquidarEmpleadoSerializer(serializers.Serializer):
    empleado_id = serializers.IntegerField(min_value=1)
    fecha_inicio = serializers.DateField()
    fecha_fin = serializers.DateField()
    tipo_nomina_id = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )


class CrearBorradorSerializer(serializers.Serializer):
    tipo_nomina_id = serializers.IntegerField(min_value=1)
    anio = serializers.IntegerField(min_value=2000, max_value=2100)
    mes = serializers.IntegerField(min_value=1, max_value=12)
    quincena = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=2
    )
    nombre = serializers.CharField(required=False, allow_blank=True, max_length=120)
    fecha_pago = serializers.DateField(required=False, allow_null=True)
    descripcion = serializers.CharField(
        required=False, allow_blank=True, max_length=300
    )


class PreviewEmpleadosSerializer(serializers.Serializer):
    tipo_nomina_id = serializers.IntegerField(min_value=1)
    anio = serializers.IntegerField(min_value=2000, max_value=2100)
    mes = serializers.IntegerField(min_value=1, max_value=12)
    quincena = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=2
    )
    encabezado_id = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )


class NominaConceptoCalculadoSerializer(serializers.ModelSerializer):
    class Meta:
        model = NominaConceptoCalculado
        fields = (
            "id",
            "codigo",
            "nombre",
            "descripcion",
            "tipo",
            "clase",
            "valor",
            "salarial",
            "afecta_ibc",
            "afecta_cesantias",
            "afecta_prima",
            "afecta_vacaciones",
            "es_novedad",
            "cantidad",
        )


class NominaEncabezadoSerializer(serializers.ModelSerializer):
    total_neto = serializers.SerializerMethodField()
    tipo_nomina_descripcion = serializers.CharField(
        source="tipo_nomina.descripcion", read_only=True
    )

    class Meta:
        model = NominaEncabezado
        fields = (
            "id",
            "nombre",
            "descripcion",
            "fecha_pago",
            "tipo_nomina",
            "tipo_nomina_descripcion",
            "fecha_inicio",
            "fecha_fin",
            "estado",
            "liquidado_por",
            "liquidado_en",
            "version_motor",
            "estado_interfaz_contabilidad",
            "documento_ct_nom",
            "documento_ct_prv",
            "documento_ct_par",
            "total_neto",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_total_neto(self, obj):
        total = obj.detalles.aggregate(s=Sum("neto"))["s"]
        return total or Decimal("0")


class NominaEncabezadoDisplaySerializer(BaseDisplaySerializer):
    class Meta(BaseDisplaySerializer.Meta):
        model = NominaEncabezado


class NominaDetalleSerializer(serializers.ModelSerializer):
    conceptos_calculados = NominaConceptoCalculadoSerializer(many=True, read_only=True)
    encabezado = NominaEncabezadoSerializer(read_only=True)

    class Meta:
        model = NominaDetalle
        fields = (
            "id",
            "encabezado",
            "empleado",
            "estado",
            "dias_netos",
            "salario_base_periodo",
            "devengado_salarial",
            "ibc_empleado",
            "ibc_empleador",
            "neto",
            "error_liquidacion",
            "bases_liquidacion",
            "conceptos_calculados",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class NominaDetalleProcesoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(
        source="empleado.nombre_completo", read_only=True
    )
    empleado_identificacion = serializers.CharField(
        source="empleado.identificacion", read_only=True
    )
    tipo_identificacion_desc = serializers.SerializerMethodField()
    tipo_contrato_desc = serializers.SerializerMethodField()
    conceptos_calculados = NominaConceptoCalculadoSerializer(many=True, read_only=True)
    novedades_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = NominaDetalle
        fields = (
            "id",
            "empleado",
            "empleado_nombre",
            "empleado_identificacion",
            "tipo_identificacion_desc",
            "tipo_contrato_desc",
            "estado",
            "neto",
            "dias_netos",
            "ibc_empleado",
            "error_liquidacion",
            "bases_liquidacion",
            "conceptos_calculados",
            "novedades_count",
        )
        read_only_fields = fields

    def get_tipo_identificacion_desc(self, obj):
        tipo = getattr(obj.empleado, "tipo_identificacion", None)
        if tipo is None:
            return ""
        return getattr(tipo, "descripcion", None) or getattr(tipo, "codigo", "") or ""

    def get_tipo_contrato_desc(self, obj):
        # Filled in NominaEncabezadoProcesoSerializer.to_representation
        # from the shared contrato lookup (avoids N+1).
        return ""


class NominaEncabezadoProcesoSerializer(serializers.ModelSerializer):
    detalles = NominaDetalleProcesoSerializer(many=True, read_only=True)
    tipo_nomina_descripcion = serializers.CharField(
        source="tipo_nomina.descripcion", read_only=True
    )
    numero_periodos_mes = serializers.IntegerField(
        source="tipo_nomina.numero_periodos_mes", read_only=True
    )
    total_neto = serializers.SerializerMethodField()
    total_devengado = serializers.SerializerMethodField()
    total_deducido = serializers.SerializerMethodField()
    liquidados = serializers.SerializerMethodField()
    errores = serializers.SerializerMethodField()

    class Meta:
        model = NominaEncabezado
        fields = (
            "id",
            "nombre",
            "descripcion",
            "fecha_pago",
            "tipo_nomina",
            "tipo_nomina_descripcion",
            "numero_periodos_mes",
            "fecha_inicio",
            "fecha_fin",
            "estado",
            "liquidado_por",
            "liquidado_en",
            "version_motor",
            "estado_interfaz_contabilidad",
            "documento_ct_nom",
            "documento_ct_prv",
            "documento_ct_par",
            "detalles",
            "total_neto",
            "total_devengado",
            "total_deducido",
            "liquidados",
            "errores",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def to_representation(self, instance):
        from ewoa.nomina.models import ContratoEmpleado

        empleado_ids = list(instance.detalles.values_list("empleado_id", flat=True))
        counts_por_empleado = {}
        if empleado_ids:
            rows = (
                NominaNovedad.objects.filter(
                    empleado_id__in=empleado_ids,
                    fecha_inicio__lte=instance.fecha_fin,
                    fecha_fin__gte=instance.fecha_inicio,
                )
                .values("empleado_id")
                .annotate(c=Count("id"))
            )
            counts_por_empleado = {r["empleado_id"]: r["c"] for r in rows}
        for detalle in instance.detalles.all():
            detalle.novedades_count = counts_por_empleado.get(detalle.empleado_id, 0)

        data = super().to_representation(instance)
        empleado_ids = [detalle["empleado"] for detalle in data.get("detalles", [])]
        contratos_por_empleado = {
            contrato.empleado_id: contrato
            for contrato in ContratoEmpleado.objects.filter(
                empleado_id__in=empleado_ids,
                tipo_nomina_id=instance.tipo_nomina_id,
                fecha_ingreso__lte=instance.fecha_fin,
            )
            .filter(
                Q(fecha_retiro__isnull=True)
                | Q(fecha_retiro__gte=instance.fecha_inicio)
            )
            .select_related("tipo_contrato")
            .order_by("empleado_id", "fecha_ingreso", "id")
        }
        for detalle in data.get("detalles", []):
            contrato = contratos_por_empleado.get(detalle["empleado"])
            detalle["contrato_id"] = contrato.pk if contrato else None
            tipo_desc = ""
            if contrato is not None and contrato.tipo_contrato_id:
                tipo_desc = contrato.tipo_contrato.descripcion or ""
            detalle["tipo_contrato_desc"] = tipo_desc
        return data

    def get_total_neto(self, obj):
        total = Decimal("0")
        for det in obj.detalles.all():
            if det.neto is not None:
                total += det.neto
        return total

    def get_total_devengado(self, obj):
        return NominaConceptoCalculado.objects.filter(
            detalle__encabezado=obj, tipo="devengo"
        ).aggregate(s=Sum("valor"))["s"] or Decimal("0")

    def get_total_deducido(self, obj):
        return NominaConceptoCalculado.objects.filter(
            detalle__encabezado=obj, tipo="deduccion"
        ).aggregate(s=Sum("valor"))["s"] or Decimal("0")

    def get_liquidados(self, obj):
        return obj.detalles.filter(estado="liquidada").count()

    def get_errores(self, obj):
        return (
            obj.detalles.exclude(error_liquidacion__isnull=True)
            .exclude(error_liquidacion="")
            .count()
        )
