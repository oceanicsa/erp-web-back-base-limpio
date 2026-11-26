from decimal import Decimal

from rest_framework import serializers

from ewoa.nomina.models import (
    EstadoNominaChoices,
    EstadoPilaChoices,
    NominaDetalle,
    NominaNovedadPila,
    PilaDetalle,
    PilaPlanilla,
    TipoNovedadPila,
)
from ewoa.nomina.services.pila.generador import AVISO_RELIQUIDACION


class TipoNovedadPilaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoNovedadPila
        fields = ("id", "codigo", "descripcion", "activo")


class NovedadPilaSerializer(serializers.ModelSerializer):
    tipo_codigo = serializers.CharField(source="tipo.codigo", read_only=True)
    tipo_descripcion = serializers.CharField(source="tipo.descripcion", read_only=True)
    empleado_nombre = serializers.SerializerMethodField()

    class Meta:
        model = NominaNovedadPila
        fields = (
            "id",
            "tipo",
            "tipo_codigo",
            "tipo_descripcion",
            "empleado",
            "empleado_nombre",
            "anio",
            "mes",
            "fecha_inicio",
            "fecha_fin",
            "dias",
            "prorroga_de",
        )
        read_only_fields = fields

    def get_empleado_nombre(self, obj) -> str:
        return str(obj.empleado)


class NovedadPilaWriteSerializer(serializers.Serializer):
    tipo = serializers.IntegerField()
    empleado = serializers.IntegerField()
    fecha_inicio = serializers.DateField()
    fecha_fin = serializers.DateField()
    prorroga_de = serializers.IntegerField(required=False, allow_null=True)


class NovedadPilaUpdateSerializer(serializers.Serializer):
    fecha_inicio = serializers.DateField()
    fecha_fin = serializers.DateField()


class PilaCrearSerializer(serializers.Serializer):
    anio = serializers.IntegerField(min_value=2000, max_value=2100)
    mes = serializers.IntegerField(min_value=1, max_value=12)
    operador = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=80
    )


class NominaPilaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    estado = serializers.CharField()
    fecha_inicio = serializers.DateField()
    fecha_fin = serializers.DateField()


class PilaDetalleSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.SerializerMethodField()
    snapshot_devengado = serializers.SerializerMethodField()
    snapshot_ibc = serializers.SerializerMethodField()
    snapshot_dias = serializers.SerializerMethodField()
    coincide_ibc = serializers.SerializerMethodField()
    ibc_nota = serializers.SerializerMethodField()

    class Meta:
        model = PilaDetalle
        fields = (
            "id",
            "secuencia",
            "empleado",
            "empleado_nombre",
            "es_linea_base",
            "devengado_salarial",
            "ibc_calculado",
            "dias_netos",
            "dias_pension",
            "snapshot_devengado",
            "snapshot_ibc",
            "snapshot_dias",
            "coincide_ibc",
            "ibc_nota",
            "fsp",
            "novedad_ing",
            "novedad_ret",
            "novedad_ige",
            "novedad_irl",
            "novedad_sln",
            "novedad_vst",
            "novedad_vac",
            "novedad_lma",
            "marca_vac_lr",
        )

    def get_empleado_nombre(self, obj) -> str:
        return str(obj.empleado)

    def _snapshot(self, obj) -> dict:
        cache = self.context.get("_snapshots") or {}
        return cache.get(
            obj.empleado_id,
            {
                "devengado": Decimal("0"),
                "ibc": Decimal("0"),
                "dias": Decimal("0"),
                "fuera": [],
            },
        )

    def get_snapshot_devengado(self, obj):
        if not obj.es_linea_base:
            return None
        return self._snapshot(obj)["devengado"]

    def get_snapshot_ibc(self, obj):
        if not obj.es_linea_base:
            return None
        return self._snapshot(obj)["ibc"]

    def get_snapshot_dias(self, obj):
        if not obj.es_linea_base:
            return None
        return self._snapshot(obj)["dias"]

    def get_coincide_ibc(self, obj) -> bool | None:
        if not obj.es_linea_base:
            return None
        return obj.ibc_calculado == self._snapshot(obj)["ibc"]

    def get_ibc_nota(self, obj) -> str:
        if not obj.es_linea_base:
            return ""
        if obj.ibc_calculado == self._snapshot(obj)["ibc"]:
            return ""
        reparto = (self.context.get("_reparto") or {}).get(obj.empleado_id)
        if reparto and reparto.get("dias_baja"):
            return _nota_por_reparto(reparto)
        return _nota_fuera(self._snapshot(obj).get("fuera") or [])


class PilaPlanillaSerializer(serializers.ModelSerializer):
    nominas = NominaPilaSerializer(many=True, read_only=True)
    detalles = PilaDetalleSerializer(many=True, read_only=True)
    advertencia = serializers.SerializerMethodField()

    class Meta:
        model = PilaPlanilla
        fields = (
            "id",
            "anio",
            "mes",
            "estado",
            "operador",
            "version_pila",
            "advertencia",
            "nominas",
            "detalles",
        )

    def get_advertencia(self, obj) -> str:
        if obj.advertencia:
            return obj.advertencia
        if obj.estado != EstadoPilaChoices.LIQUIDADA:
            return ""
        for nomina in obj.nominas.all():
            if nomina.estado != EstadoNominaChoices.LIQUIDADA:
                return str(AVISO_RELIQUIDACION)
        return ""

    def to_representation(self, instance):
        nominas = list(instance.nominas.all())
        self.context["nominas"] = nominas
        self.context["_snapshots"] = _snapshots_de_nominas(nominas)
        self.context["_reparto"] = _reparto_ibc(list(instance.detalles.all()))
        return super().to_representation(instance)


def _reparto_ibc(detalles) -> dict:
    reparto: dict[int, dict] = {}
    for detalle in detalles:
        if detalle.es_linea_base:
            continue
        fila = reparto.setdefault(
            detalle.empleado_id,
            {
                "dias_baja": 0,
                "dias_incapacidad": 0,
                "vac": False,
                "lr": False,
            },
        )
        if detalle.marca_vac_lr:
            fila["dias_baja"] += detalle.dias_pension or 0
        if detalle.novedad_vac or detalle.marca_vac_lr == "X":
            fila["vac"] = True
        if detalle.marca_vac_lr == "L":
            fila["lr"] = True
        if detalle.novedad_ige or detalle.novedad_irl:
            fila["dias_incapacidad"] += detalle.dias_pension or 0
    return reparto


def _motivo_baja(reparto: dict) -> str:
    if reparto.get("vac") and reparto.get("lr"):
        return "vacaciones y licencia remunerada"
    if reparto.get("lr"):
        return "licencia remunerada"
    return "vacaciones"


def _nota_por_reparto(reparto: dict) -> str:
    dias_baja = reparto["dias_baja"]
    motivo = _motivo_baja(reparto)
    baja = f"El IBC de la planilla baja {dias_baja} días de {motivo}."
    cierre = "IBC de la nómina conserva el de la liquidación."
    dias_inc = reparto.get("dias_incapacidad") or 0
    if not dias_inc:
        return f"{baja} {cierre}"
    sigue = f"Los {dias_inc} días de incapacidad siguen dentro de ese IBC."
    return f"{baja} {sigue} {cierre}"


def _nota_fuera(fuera: list) -> str:
    if not fuera:
        return "El IBC de la planilla no coincide con el IBC de la nómina."
    fila = fuera[0]
    nombre = fila["nombre"]
    estado = fila["estado"]
    ibc = fila["ibc"]
    return (
        "IBC de la planilla suma solo líneas liquidadas. "
        f"{nombre} está en {estado} con IBC {ibc}."
    )


def _snapshots_de_nominas(nominas) -> dict:
    totales: dict[int, dict] = {}
    if not nominas:
        return totales
    detalles = NominaDetalle.objects.filter(encabezado__in=nominas).select_related(
        "encabezado"
    )
    for detalle in detalles:
        fila = totales.setdefault(
            detalle.empleado_id,
            {
                "devengado": Decimal("0"),
                "ibc": Decimal("0"),
                "dias": Decimal("0"),
                "fuera": [],
            },
        )
        liquidada = (
            detalle.estado == EstadoNominaChoices.LIQUIDADA
            and detalle.ibc_empleado is not None
        )
        if liquidada:
            fila["devengado"] += detalle.devengado_salarial or Decimal("0")
            fila["ibc"] += detalle.ibc_empleado or Decimal("0")
            fila["dias"] += detalle.dias_netos or Decimal("0")
            continue
        if detalle.ibc_empleado is None:
            continue
        nombre = detalle.encabezado.nombre or str(detalle.encabezado_id)
        fila["fuera"].append(
            {
                "nombre": nombre,
                "estado": detalle.estado,
                "ibc": detalle.ibc_empleado,
            }
        )
    return totales
