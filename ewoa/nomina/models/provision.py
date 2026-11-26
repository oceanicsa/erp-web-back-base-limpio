# pylint: disable=duplicate-code
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


class TipoProvisionMovimiento(models.TextChoices):
    CAUSACION = "causacion", _("Causación")
    PAGO = "pago", _("Pago")


@auditlog.register()
class ProvisionMovimiento(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="provisiones",
    )
    codigo = models.CharField(_("código"), max_length=40)
    tipo = models.CharField(
        _("tipo"),
        max_length=20,
        choices=TipoProvisionMovimiento.choices,
    )
    anio = models.PositiveSmallIntegerField(_("año"))
    mes = models.PositiveSmallIntegerField(_("mes"))
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    detalle = models.ForeignKey(
        "nomina.NominaDetalle",
        on_delete=models.CASCADE,
        verbose_name=_("detalle"),
        related_name="provisiones",
        null=True,
        blank=True,
    )
    liquidacion_contrato = models.ForeignKey(
        "nomina.LiquidacionContrato",
        on_delete=models.PROTECT,
        verbose_name=_("liquidación de contrato"),
        related_name="pagos",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("movimiento de provisión")
        verbose_name_plural = _("movimientos de provisión")
        ordering = ["anio", "mes", "id"]
        db_table = "nop_provision_movimiento"

    def __str__(self) -> str:
        return f"{self.codigo} {self.tipo} {self.anio}-{self.mes:02d}"
