"""
Auditoría de propuestas de contabilización IA (HU-14 tenant).
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class ContabilidadIaAuditoria(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    origen = models.CharField(max_length=16, default="inventario", db_index=True)
    documento_inv_id = models.PositiveBigIntegerField(db_index=True)
    documento_ct_id = models.PositiveBigIntegerField(
        null=True, blank=True, db_index=True
    )
    operacion = models.CharField(max_length=64, blank=True, default="")
    prompt_version = models.CharField(max_length=32, blank=True, default="")
    modelo = models.CharField(max_length=128, blank=True, default="")
    tokens_entrada = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField(default=0)
    iteraciones = models.PositiveSmallIntegerField(default=1)
    exito = models.BooleanField(default=False)
    respuesta_json = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "ctp_contabilidad_ia_auditoria"
        verbose_name = _("auditoría contabilidad IA")
        verbose_name_plural = _("auditorías contabilidad IA")
        indexes = [
            models.Index(fields=["-created_at"], name="idx_ctb_ia_aud_fecha"),
            models.Index(
                fields=["origen", "documento_inv_id", "-created_at"],
                name="idx_ctb_ia_aud_orig_doc",
            ),
        ]
