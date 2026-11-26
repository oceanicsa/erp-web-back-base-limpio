# -*- coding: utf-8 -*-
"""Auditoría de ejecución del orquestador de retenciones."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class LogRetencionAplicada(models.Model):
    """
    Trazabilidad: qué regla se evaluó/aplicó y por qué.

    Append-only: solo ``created_at`` (sin ``updated_at``); excepción frente al
    mixin CreateUpdate del resto del ERP.

    ``on_delete=CASCADE``: al borrar el documento se eliminan sus logs de
    retención (ciclo de vida del documento tenant). No es archivo histórico
    cross-documento; la reimputación opera mientras el documento exista.
    """

    created_at = models.DateTimeField(
        _("fecha ejecución"), auto_now_add=True, db_index=True
    )
    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="logs_retencion_aplicada",
        verbose_name=_("documento"),
        help_text=_(
            "CASCADE intencional: los logs viven con el documento. "
            "No usar como archivo permanente post-borrado."
        ),
    )
    ejecucion_id = models.UUIDField(
        _("id ejecución"),
        db_index=True,
        help_text=_("Agrupa todos los logs de una corrida del orquestador."),
    )
    regla_ejecutada = models.CharField(
        _("regla ejecutada"), max_length=120, db_index=True
    )
    aplico = models.BooleanField(_("aplicó"), default=False)
    motivo = models.TextField(_("motivo"))
    valor_calculado = models.DecimalField(
        _("valor calculado"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_retefuente = models.DecimalField(
        _("valor retefuente"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_reteica = models.DecimalField(
        _("valor reteica"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    detalle = models.JSONField(_("detalle"), default=dict, blank=True)

    class Meta:
        app_label = "inventory"
        db_table = "inm_log_retencion_aplicada"
        verbose_name = _("log retención aplicada")
        verbose_name_plural = _("logs retención aplicada")
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(
                fields=["documento", "ejecucion_id"],
                name="inm_log_ret_doc_ejec_idx",
            ),
        ]

    def __str__(self) -> str:
        estado = "aplicó" if self.aplico else "no aplicó"
        return f"{self.regla_ejecutada} ({estado}) doc={self.documento_id}"
