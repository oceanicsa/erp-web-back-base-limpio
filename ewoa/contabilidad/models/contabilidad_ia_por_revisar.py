"""
Cola de movimientos contabilizados con IA pendientes de revisión.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


class EstadoContabilidadIaPorRevisarChoices(models.TextChoices):
    POR_REVISAR = "por_revisar", _("Por revisar")
    DESCUADRADO = "descuadrado", _("Descuadrado")


@auditlog.register()
class ContabilidadIaPorRevisar(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    origen = models.CharField(max_length=16, db_index=True)
    documento_id = models.PositiveBigIntegerField(db_index=True)
    tipo = models.CharField(max_length=64, blank=True, default="")
    numero = models.CharField(max_length=64, blank=True, default="")
    fecha = models.DateField(null=True, blank=True)
    tercero = models.CharField(max_length=255, blank=True, default="")
    total = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    pregunta_al_contador = models.TextField(null=True, blank=True)
    estado = models.CharField(
        max_length=32,
        choices=EstadoContabilidadIaPorRevisarChoices.choices,
        default=EstadoContabilidadIaPorRevisarChoices.POR_REVISAR,
    )
    resuelto = models.BooleanField(default=False)

    class Meta:
        db_table = "ctp_contabilidad_ia_por_revisar"
        verbose_name = _("contabilidad IA por revisar")
        verbose_name_plural = _("contabilidad IA por revisar")
        indexes = [
            models.Index(
                fields=["resuelto", "-created_at"],
                name="idx_ctb_ia_por_rev_abiertos",
            ),
        ]
