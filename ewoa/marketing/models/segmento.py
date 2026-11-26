"""Segmentos de clientes para filtrar candidatos de campaña."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel


class SegmentoMarketing(MarketingBaseModel):
    """Filtro reutilizable de clientes; las reglas pueden apuntar a un segmento."""

    nombre = models.CharField(_("nombre"), max_length=150, unique=True)
    activo = models.BooleanField(_("activo"), default=True)
    ciudad = models.ForeignKey(
        "common.Ciudad",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="segmentos_marketing",
        verbose_name=_("ciudad"),
    )
    etiquetas = models.ManyToManyField(
        "common.Etiqueta",
        blank=True,
        related_name="segmentos_marketing",
        verbose_name=_("etiquetas"),
    )
    compras_minimas = models.PositiveSmallIntegerField(
        _("compras mínimas"),
        null=True,
        blank=True,
        help_text=_("Mínimo de compras en el periodo indicado."),
    )
    dias_periodo_compras = models.PositiveSmallIntegerField(
        _("días del periodo de compras"),
        null=True,
        blank=True,
        help_text=_("Ventana hacia atrás para contar compras mínimas."),
    )
    monto_minimo_ultima_compra = models.DecimalField(
        _("monto mínimo última compra"),
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("segmento de marketing")
        verbose_name_plural = _("segmentos de marketing")
        db_table = "mkt_segmento"
        ordering = ["nombre"]

    def __str__(self) -> str:
        return self.nombre

    @property
    def display_name(self) -> str:
        return self.nombre

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_segmento

        return columnas_segmento()
