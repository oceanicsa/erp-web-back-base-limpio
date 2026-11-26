"""
Modelo de folios adquiridos (inc_folio).
"""

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class IncFolio(models.Model):
    """
    Registro de folios adquiridos.
    """

    fecha = models.DateField(
        _("fecha"),
        null=False,
        blank=False,
    )
    folios_adquiridos = models.PositiveIntegerField(
        _("folios adquiridos"),
        null=False,
        blank=False,
        validators=[MinValueValidator(1)],
    )
    factura_venta = models.CharField(
        _("factura de venta"),
        max_length=50,
        null=False,
        blank=False,
        db_index=True,
    )
    observaciones = models.TextField(
        _("observaciones"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(
        _("fecha de creación"),
        auto_now_add=True,
    )

    class Meta:
        app_label = "core"
        verbose_name = _("inc folio")
        verbose_name_plural = _("inc folios")
        db_table = "inc_folio"
        ordering = ["-fecha", "-created_at"]

    def __str__(self):
        return f"{self.fecha} - {self.folios_adquiridos} folios ({self.factura_venta})"
