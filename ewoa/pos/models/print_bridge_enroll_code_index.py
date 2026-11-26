"""Índice enroll PrintBridge → empresa (BD default, managed=False)."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class PrintBridgeEnrollCodeIndex(models.Model):
    empresa = models.ForeignKey(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="print_bridge_enroll_code_indices",
        verbose_name=_("empresa"),
    )
    code = models.CharField(_("código enroll"), max_length=6, unique=True, db_index=True)
    expires_at = models.DateTimeField(_("expira"))
    used_at = models.DateTimeField(_("usado"), null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "pos"
        db_table = "pos_print_bridge_enroll_code_index"
        verbose_name = _("índice código enroll PrintBridge")
        verbose_name_plural = _("índices código enroll PrintBridge")
        managed = False
