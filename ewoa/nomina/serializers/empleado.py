from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.nomina.models import Empleado
from ewoa.nomina.services.empleado_service import EmpleadoService
from ewoa.nomina.utils.s3_nomina import resolver_url_archivo

# CharFields con blank=True / default="" — el front envía null en selects vacíos.
_CAMPOS_TEXTO_OPCIONALES = (
    "sexo",
    "grupo_sanguineo",
    "rh",
    "estado_civil",
    "nombre2",
    "apellido2",
    "email",
    "telefono",
    "direccion",
    "observaciones",
    "tipo_revision_salarial",
)

_MENSAJE_IDENTIFICACION_DUPLICADA = "Ya existe un empleado con esa identificación."


class EmpleadoSerializer(serializers.ModelSerializer):
    foto_url = serializers.SerializerMethodField()

    def get_foto_url(self, obj: Empleado):
        return resolver_url_archivo(obj.foto)

    def validate_identificacion(self, value: str) -> str:
        normalized = EmpleadoService.normalizar_identificacion(value)
        if not normalized:
            raise serializers.ValidationError("El campo identificación es obligatorio.")
        qs = Empleado.objects.filter(identificacion=normalized)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(_MENSAJE_IDENTIFICACION_DUPLICADA)
        return normalized

    class Meta:
        model = Empleado
        fields = "__all__"
        read_only_fields = ("nombre_completo", "tercero", "created_at", "updated_at")
        extra_kwargs = {
            campo: {"allow_null": True, "required": False}
            for campo in _CAMPOS_TEXTO_OPCIONALES
        }
        extra_kwargs["identificacion"] = {
            "validators": [],
            "error_messages": {
                "unique": _MENSAJE_IDENTIFICACION_DUPLICADA,
                "required": "El campo identificación es obligatorio.",
            },
        }
        extra_kwargs["foto"] = {"allow_null": True, "required": False}

    def validate(self, attrs):
        attrs = super().validate(attrs)
        for campo in _CAMPOS_TEXTO_OPCIONALES:
            if campo in attrs and attrs[campo] is None:
                attrs[campo] = ""
        return attrs


class EmpleadoDisplaySerializer(BaseDisplaySerializer):
    foto_url = serializers.SerializerMethodField()

    def get_foto_url(self, obj: Empleado):
        return resolver_url_archivo(obj.foto)

    class Meta(BaseDisplaySerializer.Meta):
        model = Empleado
