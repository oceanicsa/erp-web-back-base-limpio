"""Índice global tenant_key PrintBridge → empresa (BD default).

Esquema / migración: erp-web-admin-back (core.PrintBridgeTenantKeyIndex).
Este modelo es solo consumidor ORM (managed=False).
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class PrintBridgeTenantKeyIndex(models.Model):
    """
    Resuelve el tenant desde tenant_key del agente (API central sin sesión ERP).
    Se sincroniza al crear/rotar print_bridge_tenant_key en la BD empresa.
    """

    empresa = models.OneToOneField(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="print_bridge_tenant_key_index",
        verbose_name=_("empresa"),
    )
    tenant_key = models.CharField(
        _("tenant key"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "pos"
        db_table = "pos_print_bridge_tenant_key_index"
        verbose_name = _("índice tenant key PrintBridge")
        verbose_name_plural = _("índices tenant key PrintBridge")
        managed = False

    def __str__(self) -> str:
        return f"PrintBridge idx empresa={self.empresa_id}"
