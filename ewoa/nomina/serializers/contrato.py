from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.nomina.models import ContratoEmpleado, RetiroMotivo
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.utils.s3_nomina import resolver_url_archivo


class ContratoEmpleadoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(
        source="empleado.nombre_completo", read_only=True
    )
    tipo_nomina_desc = serializers.CharField(
        source="tipo_nomina.descripcion", read_only=True
    )
    tipo_contrato_desc = serializers.CharField(
        source="tipo_contrato.descripcion", read_only=True
    )
    tipo_cotizante_desc = serializers.SerializerMethodField()
    sub_tipo_cotizante_desc = serializers.SerializerMethodField()
    centro_costo_desc = serializers.CharField(
        source="centro_costo.descripcion", read_only=True, allow_null=True
    )
    forma_pago_desc = serializers.CharField(
        source="forma_pago.descripcion", read_only=True, allow_null=True
    )
    banco_desc = serializers.CharField(
        source="banco.descripcion", read_only=True, allow_null=True
    )
    tipo_cuenta_desc = serializers.SerializerMethodField()
    listo_liquidacion = serializers.SerializerMethodField()
    contrato_pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = ContratoEmpleado
        fields = "__all__"
        read_only_fields = ("numero_contrato", "created_at", "updated_at")
        extra_kwargs = {
            "contrato_pdf": {"allow_null": True, "required": False},
            "forma_pago": {"allow_null": True, "required": False},
        }

    def get_listo_liquidacion(self, obj: ContratoEmpleado) -> dict:
        return ContratoEmpleadoService.obtener_estado_listo(obj)

    def get_contrato_pdf_url(self, obj: ContratoEmpleado):
        return resolver_url_archivo(obj.contrato_pdf, as_pdf=True)

    def get_tipo_cuenta_desc(self, obj: ContratoEmpleado) -> str:
        return obj.get_tipo_cuenta_display() if obj.tipo_cuenta else ""

    @staticmethod
    def _titulo_con_codigo(obj) -> str:
        if obj is None:
            return ""
        codigo = str(getattr(obj, "codigo", "") or "").strip()
        descripcion = str(getattr(obj, "descripcion", "") or "").strip()
        if codigo and descripcion:
            return f"{codigo} — {descripcion}"
        return descripcion or codigo

    def get_tipo_cotizante_desc(self, obj: ContratoEmpleado) -> str:
        return self._titulo_con_codigo(obj.tipo_cotizante)

    def get_sub_tipo_cotizante_desc(self, obj: ContratoEmpleado) -> str:
        return self._titulo_con_codigo(obj.sub_tipo_cotizante) or "Ninguno"


class ContratoEmpleadoDisplaySerializer(BaseDisplaySerializer):
    contrato_pdf_url = serializers.SerializerMethodField()

    def get_contrato_pdf_url(self, obj: ContratoEmpleado):
        return resolver_url_archivo(obj.contrato_pdf, as_pdf=True)

    class Meta(BaseDisplaySerializer.Meta):
        model = ContratoEmpleado


class RetirarContratoSerializer(serializers.Serializer):
    fecha_retiro = serializers.DateField()
    retiro_motivo = serializers.PrimaryKeyRelatedField(
        queryset=RetiroMotivo.objects.all()
    )
    observaciones = serializers.CharField(required=False, allow_blank=True, default="")
