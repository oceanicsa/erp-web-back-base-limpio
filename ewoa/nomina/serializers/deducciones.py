from decimal import Decimal

from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from ewoa.nomina.models import (
    Embargo,
    ModoEmbargo,
    Prestamo,
    PrestamoPeriodo,
    TipoExcepcionPrestamo,
)


class PrestamoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.SerializerMethodField()
    fecha = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "empleado",
            "empleado_nombre",
            "fecha",
            "monto",
            "saldo",
            "cuota",
            "fecha_inicio",
            "activo",
        )
        read_only_fields = ("id", "empleado_nombre", "fecha")
        extra_kwargs = {"saldo": {"required": False}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields["empleado"].read_only = True

    def get_empleado_nombre(self, obj) -> str:
        return str(obj.empleado)

    def get_fecha(self, obj) -> str:
        return _fecha_local(obj.created_at)

    def validate(self, attrs):
        monto = attrs.get("monto", getattr(self.instance, "monto", None))
        saldo = attrs.get("saldo", getattr(self.instance, "saldo", None))
        cuota = attrs.get("cuota", getattr(self.instance, "cuota", None))
        if self.instance is None and saldo is None and monto is not None:
            attrs["saldo"] = monto
            saldo = monto
        if saldo is not None and monto is not None and saldo > monto:
            raise serializers.ValidationError(
                {"saldo": "El saldo no puede superar el monto."}
            )
        if cuota is not None and cuota <= 0:
            raise serializers.ValidationError(
                {"cuota": "La cuota debe ser mayor que cero."}
            )
        return attrs


class PrestamoPeriodoSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrestamoPeriodo
        fields = ("id", "prestamo", "anio", "mes", "tipo", "valor")
        read_only_fields = ("id", "prestamo")

    def validate_mes(self, value):
        if not 1 <= value <= 12:
            raise serializers.ValidationError("El mes no es válido.")
        return value

    def validate_tipo(self, value):
        validos = {choice.value for choice in TipoExcepcionPrestamo}
        if value not in validos:
            raise serializers.ValidationError("El tipo de excepción no es válido.")
        return value


def _fecha_local(momento) -> str:
    if timezone.is_aware(momento):
        momento = timezone.localtime(momento)
    return momento.date().isoformat()


def anotar_pagado(qs):
    cero = Value(Decimal("0"))
    campo = DecimalField(max_digits=20, decimal_places=6)
    return qs.annotate(
        pagado_total=Coalesce(
            Sum("aplicaciones__valor"), cero, output_field=campo
        )
    )


def pagado_de_embargo(embargo) -> Decimal:
    anotado = getattr(embargo, "pagado_total", None)
    if anotado is not None:
        return Decimal(anotado)
    total = embargo.aplicaciones.aggregate(total=Sum("valor"))["total"]
    return total or Decimal("0")


class EmbargoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.SerializerMethodField()
    beneficiario_nombre = serializers.SerializerMethodField()
    fecha = serializers.SerializerMethodField()
    pagado = serializers.SerializerMethodField()

    class Meta:
        model = Embargo
        fields = (
            "id",
            "empleado",
            "empleado_nombre",
            "fecha",
            "modo",
            "valor",
            "prioridad",
            "beneficiario",
            "beneficiario_nombre",
            "saldo_pendiente",
            "pagado",
            "activo",
        )
        read_only_fields = (
            "id",
            "empleado_nombre",
            "fecha",
            "beneficiario_nombre",
            "saldo_pendiente",
            "pagado",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields["empleado"].read_only = True

    def get_empleado_nombre(self, obj) -> str:
        return str(obj.empleado)

    def get_beneficiario_nombre(self, obj) -> str:
        return str(obj.beneficiario)

    def get_fecha(self, obj) -> str:
        return _fecha_local(obj.created_at)

    def get_pagado(self, obj) -> Decimal:
        return pagado_de_embargo(obj)

    def validate(self, attrs):
        modo = attrs.get("modo", getattr(self.instance, "modo", None))
        valor = attrs.get("valor", getattr(self.instance, "valor", None))
        if modo == ModoEmbargo.PORCENTAJE and valor is not None:
            if valor <= 0 or valor > Decimal("100"):
                raise serializers.ValidationError(
                    {"valor": _("El porcentaje debe estar entre 0 y 100.")}
                )
        if self.instance is None:
            return attrs
        pagado = pagado_de_embargo(self.instance)
        if pagado > 0 and modo != self.instance.modo:
            raise serializers.ValidationError(
                {
                    "modo": _(
                        "No se puede cambiar el modo de un embargo con pagos."
                    )
                }
            )
        if modo == ModoEmbargo.FIJO and valor is not None and valor < pagado:
            raise serializers.ValidationError(
                {
                    "valor": _(
                        "El valor no puede ser menor que lo ya descontado."
                    )
                }
            )
        return attrs

    def update(self, instance, validated_data):
        pagado = pagado_de_embargo(instance)
        embargo = super().update(instance, validated_data)
        if embargo.modo == ModoEmbargo.FIJO and pagado > 0:
            embargo.saldo_pendiente = embargo.valor - pagado
            embargo.save(update_fields=["saldo_pendiente", "updated_at"])
        return embargo
