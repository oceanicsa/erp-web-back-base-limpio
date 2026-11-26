"""Ítems archivados al anular un documento contable."""

from __future__ import annotations

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


@auditlog.register()
class DocumentoCtAnuladoItem(models.Model):
    """
    Copia histórica de líneas movidas desde ctm_documento_item al anular.

    Tabla: ctm_documento_anulado_item (BD empresa).
    """

    documento = models.ForeignKey(
        DocumentoCt,
        on_delete=models.CASCADE,
        related_name="items_anulados",
        verbose_name=_("documento"),
        db_index=True,
    )
    item_id_origen = models.BigIntegerField(
        _("id ítem origen"),
        null=True,
        blank=True,
        help_text=_(
            "Identificador del registro en ctm_documento_item antes de anular."
        ),
    )
    numero_item = models.PositiveSmallIntegerField(
        _("número de ítem"),
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    cuenta_contable = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.RESTRICT,
        related_name="documento_ct_anulado_items",
        verbose_name=_("cuenta contable"),
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documento_ct_anulado_items",
        verbose_name=_("tercero"),
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documento_ct_anulado_items",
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
        help_text=_("Copia de regla_motor del ítem original al anular."),
    )
    item_created_at = models.DateTimeField(
        _("creado en (ítem original)"),
        null=True,
        blank=True,
    )
    item_updated_at = models.DateTimeField(
        _("actualizado en (ítem original)"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(_("archivado en"), auto_now_add=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_documento_anulado_item"
        verbose_name = _("ítem anulado documento contable")
        verbose_name_plural = _("ítems anulados documentos contables")
        ordering = ["documento_id", "numero_item"]
        indexes = [
            models.Index(
                fields=["documento"],
                name="idx_ctm_doc_anul_item_doc",
            ),
        ]

    def __str__(self) -> str:
        return f"Doc anulado {self.documento_id} ítem {self.numero_item}"
