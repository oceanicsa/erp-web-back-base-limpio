"""Índice global webhook ERP Pyme → empresa (BD default).

Migración física: ewoa/core/migrations/0020_erp_pyme_webhook_index.py
"""

from __future__ import annotations

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class ErpPymeWebhookIndex(models.Model):
    """Resuelve el tenant desde el token en la URL del webhook."""

    empresa = models.OneToOneField(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="erp_pyme_webhook_index",
        verbose_name=_("empresa"),
    )
    webhook_token = models.UUIDField(
        _("token webhook"),
        unique=True,
        db_index=True,
        default=uuid.uuid4,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_erp_pyme_webhook_index"
        verbose_name = _("índice webhook ERP Pyme")
        verbose_name_plural = _("índices webhook ERP Pyme")
        managed = False

    def __str__(self) -> str:
        return f"ERP Pyme webhook idx empresa={self.empresa_id}"
