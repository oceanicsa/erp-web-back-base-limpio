"""Bajas de comunicaciones comerciales (opt-out)."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel


class OptOutMarketing(MarketingBaseModel):
    """Correo que no debe volver a recibir campañas de esta empresa."""

    email = models.EmailField(_("correo"), unique=True, db_index=True)
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.SET_NULL,
        related_name="opt_outs_marketing",
        null=True,
        blank=True,
        verbose_name=_("cliente"),
    )
    motivo = models.CharField(_("motivo"), max_length=200, blank=True)

    class Meta:
        app_label = "marketing"
        verbose_name = _("baja de comunicaciones")
        verbose_name_plural = _("bajas de comunicaciones")
        db_table = "mkt_opt_out"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return self.email

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_baja

        return columnas_baja()
