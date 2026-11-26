"""Visitas del cliente al establecimiento (automáticas por venta o manuales)."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel, OrigenVisitaChoices


class VisitaCliente(MarketingBaseModel):
    """
    Una visita acumulable. Las visitas se consumen al emitir un cupón por visitas,
    de modo que el conteo siempre parte del último cupón entregado.
    """

    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.CASCADE,
        related_name="visitas",
        verbose_name=_("cliente"),
    )
    fecha = models.DateField(_("fecha"), db_index=True)
    origen = models.CharField(
        _("origen"),
        max_length=20,
        choices=OrigenVisitaChoices.choices,
        default=OrigenVisitaChoices.DOCUMENTO,
    )
    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="visitas_cliente",
        null=True,
        blank=True,
        verbose_name=_("documento"),
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="visitas_registradas",
        null=True,
        blank=True,
        verbose_name=_("usuario"),
    )
    consumida_en_cupon = models.ForeignKey(
        "marketing.Cupon",
        on_delete=models.SET_NULL,
        related_name="visitas_consumidas",
        null=True,
        blank=True,
        verbose_name=_("consumida en cupón"),
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("visita de cliente")
        verbose_name_plural = _("visitas de clientes")
        db_table = "mkt_visita_cliente"
        ordering = ["-fecha", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["documento"],
                condition=models.Q(documento__isnull=False),
                name="mkt_visita_documento_unica",
            )
        ]
        indexes = [
            models.Index(
                fields=["tercero", "consumida_en_cupon"],
                name="mkt_visita_tercero_cupon_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tercero} - {self.fecha}"

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_visita

        return columnas_visita()
