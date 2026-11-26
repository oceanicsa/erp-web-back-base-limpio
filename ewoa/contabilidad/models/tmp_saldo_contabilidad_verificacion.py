"""Tabla temporal — resultados de verificación de saldos contables."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


class TmpSaldoContabilidadVerificacion(models.Model):
    """
    Almacena diferencias entre saldos del sistema y saldos recalculados.

    Tabla: tmp_saldo_contabilidad_verificacion (BD empresa).
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="tmp_saldos_contabilidad_verificacion",
        verbose_name=_("usuario"),
    )
    identificador = models.CharField(
        _("identificador"),
        max_length=14,
    )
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
        on_delete=models.CASCADE,
        related_name="tmp_saldos_contabilidad_verificacion",
        verbose_name=_("cuenta contable"),
        db_column="cuenta_contable_id",
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="tmp_saldos_contabilidad_verificacion",
        verbose_name=_("tercero"),
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="tmp_saldos_contabilidad_verificacion",
        verbose_name=_("centro de costo"),
    )
    saldo_anterior_sistema = models.DecimalField(
        _("saldo anterior sistema"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_debitos_sistema = models.DecimalField(
        _("total débitos sistema"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_creditos_sistema = models.DecimalField(
        _("total créditos sistema"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    saldo_anterior_calculado = models.DecimalField(
        _("saldo anterior calculado"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_debitos_calculado = models.DecimalField(
        _("total débitos calculado"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_creditos_calculado = models.DecimalField(
        _("total créditos calculado"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    saldo_anterior_ajuste = models.DecimalField(
        _("saldo anterior ajuste"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_debitos_ajuste = models.DecimalField(
        _("total débitos ajuste"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    total_creditos_ajuste = models.DecimalField(
        _("total créditos ajuste"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "tmp_saldo_contabilidad_verificacion"
        verbose_name = _("tmp saldo contabilidad verificación")
        verbose_name_plural = _("tmp saldos contabilidad verificación")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["usuario"], name="idx_tmp_sctb_ver_usuario"),
            models.Index(fields=["identificador"], name="idx_tmp_sctb_ver_ident"),
            models.Index(fields=["anio"], name="idx_tmp_sctb_ver_anio"),
            models.Index(fields=["mes"], name="idx_tmp_sctb_ver_mes"),
            models.Index(fields=["cuenta_contable"], name="idx_tmp_sctb_ver_cuenta"),
        ]

    def __str__(self) -> str:
        cuenta = getattr(
            self.cuenta_contable,
            "cuenta_contable",
            self.cuenta_contable_id,
        )
        return f"{self.identificador} - {self.anio}-{self.mes:02d} {cuenta}"
