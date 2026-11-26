import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


class EstadoPilaChoices(models.TextChoices):
    BORRADOR = "borrador", _("Borrador")
    LIQUIDADA = "liquidada", _("Liquidada")
    OBSOLETA = "obsoleta", _("Obsoleta")


@auditlog.register()
class PilaPlanilla(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    anio = models.PositiveSmallIntegerField(_("año"))
    mes = models.PositiveSmallIntegerField(_("mes"))
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=EstadoPilaChoices.choices,
        default=EstadoPilaChoices.BORRADOR,
        db_index=True,
    )
    operador = models.CharField(_("operador"), max_length=80, blank=True, default="")
    version_pila = models.PositiveIntegerField(_("versión"), default=1)
    tipo_planilla = models.CharField(
        _("tipo de planilla"),
        max_length=1,
        default="E",
    )
    advertencia = models.TextField(_("advertencia"), blank=True, default="")
    nominas = models.ManyToManyField(
        "nomina.NominaEncabezado",
        verbose_name=_("nóminas incluidas"),
        related_name="pilas",
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("planilla PILA")
        verbose_name_plural = _("planillas PILA")
        ordering = ["-anio", "-mes", "-version_pila"]
        db_table = "pila_planilla"
        constraints = [
            models.UniqueConstraint(
                fields=["anio", "mes", "version_pila", "tipo_planilla"],
                name="pila_planilla_periodo_version_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"PILA {self.anio}-{self.mes:02d} v{self.version_pila}"


@auditlog.register()
class PilaDetalle(TimestampedModel):
    planilla = models.ForeignKey(
        PilaPlanilla,
        on_delete=models.CASCADE,
        verbose_name=_("planilla"),
        related_name="detalles",
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="pilas_detalle",
    )
    contrato = models.ForeignKey(
        "nomina.ContratoEmpleado",
        on_delete=models.PROTECT,
        verbose_name=_("contrato"),
        related_name="pilas_detalle",
        null=True,
        blank=True,
    )
    secuencia = models.PositiveIntegerField(_("secuencia"), default=1)
    es_linea_base = models.BooleanField(_("línea base"), default=True)
    devengado_salarial = models.DecimalField(
        _("devengado salarial"), max_digits=20, decimal_places=6, default=0
    )
    ibc_calculado = models.DecimalField(
        _("IBC calculado"), max_digits=20, decimal_places=6, default=0
    )
    dias_netos = models.DecimalField(
        _("días netos"), max_digits=10, decimal_places=4, default=0
    )
    dias_pension = models.PositiveSmallIntegerField(_("días pensión"), default=0)
    dias_salud = models.PositiveSmallIntegerField(_("días salud"), default=0)
    dias_riesgos = models.PositiveSmallIntegerField(_("días riesgos"), default=0)
    dias_ccf = models.PositiveSmallIntegerField(_("días CCF"), default=0)
    fsp = models.DecimalField(
        _("fondo de solidaridad"), max_digits=20, decimal_places=6, default=0
    )
    novedad_ing = models.BooleanField(_("ingreso"), default=False)
    novedad_ret = models.BooleanField(_("retiro"), default=False)
    novedad_ige = models.BooleanField(_("incapacidad"), default=False)
    novedad_irl = models.BooleanField(_("incapacidad laboral"), default=False)
    novedad_sln = models.BooleanField(_("SLN"), default=False)
    novedad_vst = models.BooleanField(_("variación de salario"), default=False)
    novedad_vac = models.BooleanField(_("vacaciones"), default=False)
    novedad_lma = models.BooleanField(_("licencia de maternidad"), default=False)
    marca_vac_lr = models.CharField(
        _("marca VAC/LR"),
        max_length=1,
        blank=True,
        default="",
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("detalle PILA")
        verbose_name_plural = _("detalles PILA")
        ordering = ["secuencia", "id"]
        db_table = "pila_detalle"

    def __str__(self) -> str:
        return f"{self.planilla} / {self.empleado_id}"


@auditlog.register()
class NominaNovedadPila(TimestampedModel):
    tipo = models.ForeignKey(
        "nomina.TipoNovedadPila",
        on_delete=models.PROTECT,
        verbose_name=_("tipo"),
        related_name="novedades",
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="novedades_pila",
    )
    anio = models.PositiveSmallIntegerField(_("año"))
    mes = models.PositiveSmallIntegerField(_("mes"))
    fecha_inicio = models.DateField(_("fecha inicio"))
    fecha_fin = models.DateField(_("fecha fin"))
    dias = models.PositiveSmallIntegerField(_("días"))
    prorroga_de = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        verbose_name=_("prórroga de"),
        related_name="prorrogas",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("novedad PILA")
        verbose_name_plural = _("novedades PILA")
        ordering = ["-anio", "-mes", "empleado_id", "id"]
        db_table = "nomina_novedad_pila"

    def __str__(self) -> str:
        return f"{self.tipo_id} {self.empleado_id} {self.anio}-{self.mes:02d}"
