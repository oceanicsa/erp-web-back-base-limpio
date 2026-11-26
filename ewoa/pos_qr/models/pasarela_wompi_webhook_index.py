"""Índice global webhook Wompi → empresa (BD default compartida).

Esquema / migración: erp-web-admin-back (core.PasarelaWompiWebhookIndex).
Este modelo es solo consumidor ORM (managed=False).
"""

from __future__ import annotations

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class PasarelaWompiWebhookIndex(models.Model):
    """
    Resuelve el tenant desde el token de webhook público sin autenticación.
    Se sincroniza al guardar PasarelaWompiConfig en la BD empresa.
    """

    empresa = models.OneToOneField(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="pasarela_wompi_webhook_index",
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
        app_label = "pos_qr"
        db_table = "pos_qr_pasarela_wompi_webhook_index"
        verbose_name = _("índice webhook Wompi")
        verbose_name_plural = _("índices webhook Wompi")
        managed = False

    def __str__(self) -> str:
        return f"Wompi webhook idx empresa={self.empresa_id}"
