"""Log de eventos del módulo Servicio al Cliente."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel, TipoEventoCampaniaChoices


class EventoCampaniaMarketing(MarketingBaseModel):
    """Traza acciones de campaña más allá del envío de correo."""

    tipo = models.CharField(
        _("tipo"),
        max_length=30,
        choices=TipoEventoCampaniaChoices.choices,
        db_index=True,
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_marketing",
        verbose_name=_("cliente"),
    )
    regla = models.ForeignKey(
        "marketing.ReglaCampania",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
        verbose_name=_("regla"),
    )
    envio = models.ForeignKey(
        "marketing.EnvioMarketing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
        verbose_name=_("envío"),
    )
    cupon = models.ForeignKey(
        "marketing.Cupon",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
        verbose_name=_("cupón"),
    )
    detalle = models.JSONField(_("detalle"), default=dict, blank=True)

    class Meta:
        app_label = "marketing"
        verbose_name = _("evento de campaña")
        verbose_name_plural = _("eventos de campaña")
        db_table = "mkt_evento_campania"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["tipo", "created_at"], name="mkt_evento_tipo_creado_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tipo} #{self.pk}"
