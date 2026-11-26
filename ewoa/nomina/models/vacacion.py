from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


class TipoVacacionMovimiento(models.TextChoices):
    DISFRUTE = "disfrute", _("Disfrute")
    DINERO = "dinero", _("Dinero")
    CIERRE = "cierre", _("Cierre")


@auditlog.register()
class VacacionMovimiento(TimestampedModel):
    contrato = models.ForeignKey(
        "nomina.ContratoEmpleado",
        on_delete=models.PROTECT,
        verbose_name=_("contrato"),
        related_name="vacaciones",
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="vacaciones",
    )
    tipo = models.CharField(
        _("tipo"),
        max_length=20,
        choices=TipoVacacionMovimiento.choices,
    )
    fecha_inicio = models.DateField(_("fecha inicio"))
    fecha_fin = models.DateField(_("fecha fin"), null=True, blank=True)
    dias_habiles = models.DecimalField(
        _("días hábiles"),
        max_digits=8,
        decimal_places=4,
    )
    dias_calendario = models.PositiveSmallIntegerField(
        _("días calendario"),
        default=0,
    )
    novedad = models.ForeignKey(
        "nomina.NominaNovedad",
        on_delete=models.SET_NULL,
        verbose_name=_("novedad"),
        related_name="vacaciones",
        null=True,
        blank=True,
    )
    liquidacion_contrato = models.ForeignKey(
        "nomina.LiquidacionContrato",
        on_delete=models.SET_NULL,
        verbose_name=_("liquidación de contrato"),
        related_name="vacaciones",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("movimiento de vacaciones")
        verbose_name_plural = _("movimientos de vacaciones")
        ordering = ["fecha_inicio", "id"]
        db_table = "nop_vacacion_movimiento"

    def __str__(self) -> str:
        return (
            f"{self.tipo} {self.empleado_id} "
            f"{self.fecha_inicio} {self.dias_habiles}"
        )
