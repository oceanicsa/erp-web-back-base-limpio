# pylint: disable=duplicate-code
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class LiquidacionContrato(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="liquidaciones_contrato",
    )
    contrato = models.ForeignKey(
        "nomina.ContratoEmpleado",
        on_delete=models.PROTECT,
        verbose_name=_("contrato"),
        related_name="liquidaciones_contrato",
    )
    fecha_retiro = models.DateField(_("fecha de retiro"))
    retiro_motivo = models.ForeignKey(
        "nomina.RetiroMotivo",
        on_delete=models.PROTECT,
        verbose_name=_("motivo de retiro"),
        related_name="liquidaciones_contrato",
    )
    neto_pendiente = models.DecimalField(
        _("neto pendiente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    provision_pagada = models.DecimalField(
        _("provisión pagada"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    liquidar_indemnizacion = models.BooleanField(
        _("liquidar indemnización"),
        default=False,
    )
    detalles_generados = models.JSONField(
        _("detalles generados"),
        default=list,
        blank=True,
    )
    detalles_reliquidados = models.JSONField(
        _("detalles reliquidados"),
        default=list,
        blank=True,
    )
    valor_indemnizacion = models.DecimalField(
        _("valor indemnización"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("liquidación de contrato")
        verbose_name_plural = _("liquidaciones de contrato")
        ordering = ["-id"]
        db_table = "nop_liquidacion_contrato"

    def __str__(self) -> str:
        return f"{self.empleado_id} {self.fecha_retiro}"
