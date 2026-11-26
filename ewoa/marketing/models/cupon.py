"""Cupones emitidos a clientes por las campañas."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    MarketingBaseModel,
    TipoDescuentoChoices,
)


class Cupon(MarketingBaseModel):
    """Beneficio nominal, con vigencia y una sola redención."""

    codigo = models.CharField(
        _("código"),
        max_length=20,
        unique=True,
        db_index=True,
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.CASCADE,
        related_name="cupones",
        verbose_name=_("cliente"),
    )
    regla = models.ForeignKey(
        "marketing.ReglaCampania",
        on_delete=models.PROTECT,
        related_name="cupones",
        verbose_name=_("regla"),
    )
    tipo_descuento = models.CharField(
        _("tipo de descuento"),
        max_length=20,
        choices=TipoDescuentoChoices.choices,
    )
    valor_descuento = models.DecimalField(
        _("valor del descuento"),
        max_digits=12,
        decimal_places=2,
    )
    vigencia_desde = models.DateField(_("vigente desde"))
    vigencia_hasta = models.DateField(_("vigente hasta"))
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=EstadoCuponChoices.choices,
        default=EstadoCuponChoices.EMITIDO,
        db_index=True,
    )
    documento_redencion = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.SET_NULL,
        related_name="cupones_redimidos",
        null=True,
        blank=True,
        verbose_name=_("documento de redención"),
    )
    redimido_en = models.DateTimeField(
        _("fecha de redención"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("cupón")
        verbose_name_plural = _("cupones")
        db_table = "mkt_cupon"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["tercero", "estado"], name="mkt_cupon_tercero_estado_idx"
            ),
            models.Index(fields=["regla", "estado"], name="mkt_cupon_regla_estado_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} - {self.tercero}"

    @property
    def display_name(self) -> str:
        return self.codigo

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_cupon

        return columnas_cupon()
