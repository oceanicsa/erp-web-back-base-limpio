"""
Modelos PrintBridge — agente local, impresoras y cola de trabajos.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from ewoa.inventory.models.bodega import Bodega


class PrintBridgeAgente(models.Model):
    """Instalación PrintBridge en un PC del local."""

    ESTADO_ACTIVO = "activo"
    ESTADO_REVOCADO = "revocado"
    ESTADO_CHOICES = (
        (ESTADO_ACTIVO, "Activo"),
        (ESTADO_REVOCADO, "Revocado"),
    )

    agent_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.CASCADE,
        related_name="print_bridge_agentes",
        null=True,
        blank=True,
    )
    nombre_equipo = models.CharField(max_length=200, blank=True, default="")
    machine_fingerprint = models.CharField(max_length=128, blank=True, default="")
    estado = models.CharField(
        max_length=20, choices=ESTADO_CHOICES, default=ESTADO_ACTIVO
    )
    refresh_token_hash = models.CharField(max_length=128, blank=True, default="")
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="print_bridge_agentes_registrados",
    )
    version_agente = models.CharField(max_length=40, blank=True, default="")
    ultimo_ping = models.DateTimeField(null=True, blank=True)
    ultima_ip = models.GenericIPAddressField(null=True, blank=True)
    channel_group = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pos_print_bridge_agente"
        indexes = [
            models.Index(fields=["bodega", "estado"]),
        ]

    def __str__(self) -> str:
        return f"PrintBridge {self.agent_uuid} ({self.bodega_id})"

    @property
    def ws_group_name(self) -> str:
        return f"print_bridge_agent_{self.agent_uuid}"


class PrintBridgeImpresora(models.Model):
    """Impresora física reportada por un agente."""

    agente = models.ForeignKey(
        PrintBridgeAgente,
        on_delete=models.CASCADE,
        related_name="impresoras",
    )
    local_printer_id = models.CharField(max_length=512)
    nombre = models.CharField(max_length=300)
    descripcion = models.CharField(max_length=500, blank=True, default="")
    activa = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pos_print_bridge_impresora"
        unique_together = (("agente", "local_printer_id"),)

    def __str__(self) -> str:
        return self.nombre


class PrintBridgeEnrollCode(models.Model):
    """Código temporal para emparejar agente (wizard)."""

    code = models.CharField(max_length=8, unique=True)
    bodega = models.ForeignKey(
        Bodega, on_delete=models.CASCADE, null=True, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "pos_print_bridge_enroll_code"

    @property
    def is_valid(self) -> bool:
        if self.used_at:
            return False
        return timezone.now() < self.expires_at


class PrintBridgeJob(models.Model):
    """Trabajo de impresión en cola o historial."""

    ESTADO_QUEUED = "queued"
    ESTADO_SENT = "sent"
    ESTADO_PRINTING = "printing"
    ESTADO_DONE = "done"
    ESTADO_FAILED = "failed"
    ESTADO_CHOICES = (
        (ESTADO_QUEUED, "En cola"),
        (ESTADO_SENT, "Enviado WS"),
        (ESTADO_PRINTING, "Imprimiendo"),
        (ESTADO_DONE, "OK"),
        (ESTADO_FAILED, "Fallido"),
    )

    agente = models.ForeignKey(
        PrintBridgeAgente,
        on_delete=models.CASCADE,
        related_name="jobs",
    )
    impresora = models.ForeignKey(
        PrintBridgeImpresora,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="jobs",
    )
    titulo = models.CharField(max_length=200, default="Oceanic POS")
    content_base64 = models.TextField()
    tipo = models.CharField(max_length=40, blank=True, default="raw")
    documento_id = models.IntegerField(null=True, blank=True)
    estado = models.CharField(
        max_length=20, choices=ESTADO_CHOICES, default=ESTADO_QUEUED
    )
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pos_print_bridge_job"
        indexes = [
            models.Index(fields=["agente", "estado"]),
        ]
