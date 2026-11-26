from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import SIN_INTERFAZAR
from ewoa.nomina.models.catalogos import TimestampedModel


class EstadoNominaChoices(models.TextChoices):
    BORRADOR = "borrador", _("Borrador")
    LIQUIDADA_PARCIAL = "liquidada_parcial", _("Liquidada parcial")
    LIQUIDADA = "liquidada", _("Liquidada")
    ENVIADA_DIAN = "enviada_dian", _("Enviada DIAN")


@auditlog.register()
class NominaEncabezado(TimestampedModel):
    tipo_nomina = models.ForeignKey(
        "nomina.TipoNomina",
        on_delete=models.PROTECT,
        verbose_name=_("tipo de nómina"),
        related_name="nominas",
    )
    nombre = models.CharField(_("nombre"), max_length=120, default="")
    descripcion = models.CharField(
        _("descripción"), max_length=300, blank=True, default=""
    )
    fecha_pago = models.DateField(_("fecha de pago"), null=True, blank=True)
    fecha_inicio = models.DateField(_("fecha inicio"))
    fecha_fin = models.DateField(_("fecha fin"))
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=EstadoNominaChoices.choices,
        default=EstadoNominaChoices.BORRADOR,
        db_index=True,
    )
    liquidado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name=_("liquidado por"),
        related_name="nominas_liquidadas",
        null=True,
        blank=True,
    )
    liquidado_en = models.DateTimeField(_("liquidado en"), null=True, blank=True)
    version_motor = models.CharField(_("versión motor"), max_length=20, default="v1")
    estado_interfaz_contabilidad = models.PositiveSmallIntegerField(
        _("estado interfaz contabilidad"),
        default=SIN_INTERFAZAR,
        db_index=True,
    )
    documento_ct_nom = models.ForeignKey(
        "contabilidad.DocumentoCt",
        on_delete=models.SET_NULL,
        related_name="nominas_nom",
        verbose_name=_("comprobante nómina"),
        null=True,
        blank=True,
    )
    documento_ct_prv = models.ForeignKey(
        "contabilidad.DocumentoCt",
        on_delete=models.SET_NULL,
        related_name="nominas_prv",
        verbose_name=_("comprobante provisiones"),
        null=True,
        blank=True,
    )
    documento_ct_par = models.ForeignKey(
        "contabilidad.DocumentoCt",
        on_delete=models.SET_NULL,
        related_name="nominas_par",
        verbose_name=_("comprobante parafiscales"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("nómina encabezado")
        verbose_name_plural = _("nóminas encabezado")
        ordering = ["-fecha_fin", "-id"]
        db_table = "nomina_encabezado"
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_nomina", "fecha_inicio", "fecha_fin"],
                name="nomina_encabezado_periodo_uniq",
            )
        ]
        permissions = [
            ("liquidar", "Puede liquidar nómina"),
            ("reabrir", "Puede devolver nómina a borrador"),
        ]

    def __str__(self) -> str:
        return f"{self.tipo_nomina} {self.fecha_inicio}–{self.fecha_fin}"


@auditlog.register()
class NominaDetalle(TimestampedModel):
    encabezado = models.ForeignKey(
        NominaEncabezado,
        on_delete=models.CASCADE,
        verbose_name=_("encabezado"),
        related_name="detalles",
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="nominas_detalle",
    )
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=EstadoNominaChoices.choices,
        default=EstadoNominaChoices.BORRADOR,
        db_index=True,
    )
    error_liquidacion = models.TextField(_("error liquidación"), blank=True, null=True)
    dias_netos = models.DecimalField(
        _("días netos"), max_digits=10, decimal_places=4, null=True, blank=True
    )
    salario_base_periodo = models.DecimalField(
        _("salario base período"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    devengado_salarial = models.DecimalField(
        _("devengado salarial"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    ibc_empleado = models.DecimalField(
        _("IBC empleado"), max_digits=20, decimal_places=6, null=True, blank=True
    )
    ibc_empleador = models.DecimalField(
        _("IBC empleador"), max_digits=20, decimal_places=6, null=True, blank=True
    )
    neto = models.DecimalField(
        _("neto"), max_digits=20, decimal_places=6, null=True, blank=True
    )
    desprendible_enviado_en = models.DateTimeField(
        _("desprendible enviado en"),
        null=True,
        blank=True,
    )
    bases_liquidacion = models.JSONField(
        _("bases liquidación"), default=dict, blank=True
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.PROTECT,
        related_name="nominas_detalle",
        verbose_name=_("centro de costo al liquidar"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("nómina detalle")
        verbose_name_plural = _("nóminas detalle")
        ordering = ["id"]
        db_table = "nomina_detalle"
        constraints = [
            models.UniqueConstraint(
                fields=["encabezado", "empleado"],
                name="nomina_detalle_encabezado_empleado_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.encabezado} / {self.empleado}"


@auditlog.register()
class NominaConceptoCalculado(TimestampedModel):
    detalle = models.ForeignKey(
        NominaDetalle,
        on_delete=models.CASCADE,
        verbose_name=_("detalle"),
        related_name="conceptos_calculados",
    )
    concepto = models.ForeignKey(
        "nomina.NominaConcepto",
        on_delete=models.PROTECT,
        verbose_name=_("concepto"),
        related_name="calculados",
    )
    codigo = models.CharField(_("código"), max_length=40, db_index=True)
    nombre = models.CharField(_("nombre"), max_length=120)
    descripcion = models.CharField(
        _("descripción"), max_length=500, blank=True, default=""
    )
    tipo = models.CharField(_("tipo"), max_length=20)
    clase = models.CharField(_("clase"), max_length=20)
    valor = models.DecimalField(_("valor"), max_digits=20, decimal_places=6)
    salarial = models.BooleanField(default=False)
    afecta_ibc = models.BooleanField(default=False)
    afecta_cesantias = models.BooleanField(default=False)
    afecta_prima = models.BooleanField(default=False)
    afecta_vacaciones = models.BooleanField(default=False)
    es_novedad = models.BooleanField(_("originada en novedad"), default=False)
    novedad = models.ForeignKey(
        "nomina.NominaNovedad",
        on_delete=models.SET_NULL,
        verbose_name=_("novedad"),
        related_name="conceptos_calculados",
        null=True,
        blank=True,
    )
    cantidad = models.DecimalField(
        _("cantidad"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    excluir_plano_banco = models.BooleanField(
        _("excluir plano banco"),
        default=False,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("concepto calculado")
        verbose_name_plural = _("conceptos calculados")
        ordering = ["id"]
        db_table = "nomina_concepto_calculado"

    def __str__(self) -> str:
        return f"{self.codigo} = {self.valor}"
