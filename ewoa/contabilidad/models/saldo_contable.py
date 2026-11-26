"""Saldos contables mensuales por cuenta, tercero y centro de costo."""

from __future__ import annotations

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


@auditlog.register()
class SaldoContable(models.Model):
    """
    Acumulado de saldos por período y llave contable.

    Tabla: cte_saldo_contable (BD empresa).
    Llave única: año + mes + cuenta contable + tercero + centro de costo.
    Los totales se actualizan vía triggers/SP al mover ctm_documento_item.
    """

    anio = models.PositiveIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(13)],
        help_text=_("Mes 1-12 operativo; 13 = período de cierre contable."),
    )
    cuenta_contable = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.RESTRICT,
        related_name="saldos_contables",
        verbose_name=_("cuenta contable"),
        db_index=True,
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="saldos_contables",
        verbose_name=_("tercero"),
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="saldos_contables",
        verbose_name=_("centro de costo"),
    )
    saldo_anterior = models.DecimalField(
        _("saldo anterior"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_debitos = models.DecimalField(
        _("total débitos"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_creditos = models.DecimalField(
        _("total créditos"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "cte_saldo_contable"
        verbose_name = _("saldo contable")
        verbose_name_plural = _("saldos contables")
        ordering = ["anio", "mes", "cuenta_contable_id"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "anio",
                    "mes",
                    "cuenta_contable",
                    "tercero",
                    "centro_costo",
                ],
                name="uq_cte_saldo_contable_llave",
            ),
        ]
        indexes = [
            models.Index(
                fields=["anio", "mes"],
                name="idx_cte_saldo_anio_mes",
            ),
            models.Index(
                fields=["cuenta_contable", "anio", "mes"],
                name="idx_cte_saldo_cuenta_periodo",
            ),
        ]

    def __str__(self) -> str:
        cuenta = getattr(
            self.cuenta_contable,
            "cuenta_contable",
            self.cuenta_contable_id,
        )
        return f"{self.anio}-{self.mes:02d} {cuenta}"

    @property
    def saldo_periodo(self) -> Decimal:
        """Movimiento neto del período (débitos − créditos)."""
        return self.total_debitos - self.total_creditos

    @property
    def saldo_final(self) -> Decimal:
        """Saldo al cierre del período antes de arrastrar al siguiente."""
        return self.saldo_anterior + self.saldo_periodo
