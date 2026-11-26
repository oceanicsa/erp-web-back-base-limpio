"""Ítems (movimientos) de documentos contables."""

from __future__ import annotations

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


class DebitoCreditoChoices(models.TextChoices):
    DEBITO = "D", _("Débito")
    CREDITO = "C", _("Crédito")


@auditlog.register()
class DocumentoCtItem(models.Model):
    """
    Línea de movimiento contable (débito/crédito) de un documento.

    Tabla: ctm_documento_item (BD empresa).
    Índice único: documento + numero_item (1..n por documento).
    """

    documento = models.ForeignKey(
        DocumentoCt,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name=_("documento"),
        db_index=True,
    )
    numero_item = models.PositiveSmallIntegerField(
        _("número de ítem"),
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    cuenta_contable = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.RESTRICT,
        related_name="documento_ct_items",
        verbose_name=_("cuenta contable"),
        db_index=True,
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documento_ct_items",
        verbose_name=_("tercero"),
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documento_ct_items",
        verbose_name=_("centro de costo"),
    )
    valor_movimiento = models.DecimalField(
        _("valor movimiento"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    debito_credito = models.CharField(
        _("débito / crédito"),
        max_length=1,
        choices=DebitoCreditoChoices.choices,
    )
    tarifa_origen = models.DecimalField(
        _("tarifa origen"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    valor_tarifa_origen = models.DecimalField(
        _("valor tarifa origen"),
        max_digits=18,
        decimal_places=6,
        default=Decimal("0"),
    )
    base_tarifa_origen = models.DecimalField(
        _("base tarifa origen"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    tarifa_iva_origen = models.DecimalField(
        _("tarifa IVA origen"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        help_text=_("Usado en movimientos de tipo reteiva."),
    )
    observaciones = models.TextField(
        _("observaciones"),
        blank=True,
        default="",
    )
    regla_motor = models.JSONField(
        _("regla motor"),
        blank=True,
        default=dict,
        help_text=_(
            "Metadatos estructurados del motor de reglas "
            "(capa forma_pago / retencion / tipo_inventario / gasto / …). "
            "Sustituye el parseo de observaciones."
        ),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_documento_item"
        verbose_name = _("ítem documento contable")
        verbose_name_plural = _("ítems documentos contables")
        ordering = ["documento_id", "numero_item"]
        constraints = [
            models.UniqueConstraint(
                fields=["documento", "numero_item"],
                name="uq_ctm_documento_item_documento_numero",
            ),
        ]
        indexes = [
            models.Index(
                fields=["cuenta_contable"],
                name="idx_ctm_doc_item_cuenta",
            ),
        ]

    def __str__(self) -> str:
        cuenta = getattr(
            self.cuenta_contable,
            "cuenta_contable",
            self.cuenta_contable_id,
        )
        return (
            f"Doc {self.documento_id} ítem {self.numero_item}: "
            f"{self.debito_credito} {cuenta}"
        )

    def es_debito(self) -> bool:
        return self.debito_credito == DebitoCreditoChoices.DEBITO

    def es_credito(self) -> bool:
        return self.debito_credito == DebitoCreditoChoices.CREDITO
