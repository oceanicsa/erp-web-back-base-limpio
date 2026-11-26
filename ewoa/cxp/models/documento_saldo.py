"""Modelos de documento y saldos CxP."""

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.forma_pago import FormaDePago


@auditlog.register()
class DocumentoCxp(models.Model):
    """Registro CxP por documento de inventario."""

    documento = models.OneToOneField(
        Documento,
        on_delete=models.RESTRICT,
        related_name="cxp_documento",
        verbose_name=_("documento"),
    )
    forma_de_pago = models.ForeignKey(
        FormaDePago,
        on_delete=models.RESTRICT,
        related_name="cxp_documentos",
        verbose_name=_("forma de pago"),
    )
    fecha_vencimiento = models.DateField(_("fecha vencimiento"))
    valor_obligacion = models.DecimalField(
        _("valor obligación"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_notas_debito = models.DecimalField(
        _("valor notas débito"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_notas_credito = models.DecimalField(
        _("valor notas crédito"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "cxp"
        db_table = "inm_documento_cxp"
        verbose_name = _("documento CxP")
        verbose_name_plural = _("documentos CxP")

    def __str__(self) -> str:
        return f"CxP {self.documento_id} — {self.saldo}"


@auditlog.register()
class SaldoCxp(models.Model):
    """Saldo CxP por año, mes y documento."""

    anio = models.PositiveSmallIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    documento = models.ForeignKey(
        Documento,
        on_delete=models.RESTRICT,
        related_name="cxp_saldos",
        verbose_name=_("documento"),
        db_index=True,
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "cxp"
        db_table = "cpe_saldo_cxp"
        verbose_name = _("saldo CxP")
        verbose_name_plural = _("saldos CxP")
        constraints = [
            models.UniqueConstraint(
                fields=("anio", "mes", "documento"),
                name="cxp_uq_saldo_anio_mes_documento",
            )
        ]
        indexes = [
            models.Index(
                fields=["anio", "mes", "documento"], name="cxp_ix_saldo_a_m_doc"
            )
        ]

    def __str__(self) -> str:
        return f"{self.anio}-{self.mes:02d} doc={self.documento_id} saldo={self.saldo}"


@auditlog.register()
class SaldoAnticipoTerceroCxp(models.Model):
    """Saldo de anticipo por tercero y período para CxP."""

    anio = models.PositiveSmallIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(2999)],
        null=False,
    )
    mes = models.PositiveSmallIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        null=False,
    )
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        related_name="cxp_saldos_anticipo",
        verbose_name=_("tercero"),
        null=False,
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        null=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "cxp"
        db_table = "cpe_saldo_anticipo_tercero"
        verbose_name = _("saldo anticipo tercero CxP")
        verbose_name_plural = _("saldos anticipo tercero CxP")
        constraints = [
            models.UniqueConstraint(
                fields=("anio", "mes", "tercero"),
                name="cxp_uq_saldo_anticipo_anio_mes_tercero",
            )
        ]
        indexes = [
            models.Index(
                fields=["anio", "mes", "tercero"],
                name="cxp_ix_saldo_anticipo_a_m_ter",
            )
        ]

    def __str__(self) -> str:
        return (
            f"{self.anio}-{self.mes:02d} tercero={self.tercero_id} saldo={self.saldo}"
        )
