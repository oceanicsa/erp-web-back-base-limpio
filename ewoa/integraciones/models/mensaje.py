"""Buzón de comandos por empresa (tenant)."""

from __future__ import annotations

import uuid

from django.db import models


class EstadoIntegracionMensaje(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    EN_PROCESO = "en_proceso", "En proceso"
    APLICADO = "aplicado", "Aplicado"
    RECHAZADO = "rechazado", "Rechazado"
    CANCELADO = "cancelado", "Cancelado"


class IntegracionMensaje(models.Model):
    """Un comando recibido por la pasarela."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cliente_id = models.CharField(max_length=64, db_index=True)
    operacion = models.CharField(max_length=64, db_index=True)
    llave_idempotencia = models.CharField(max_length=128)
    payload = models.JSONField(default=dict)
    estado = models.CharField(
        max_length=20,
        choices=EstadoIntegracionMensaje.choices,
        default=EstadoIntegracionMensaje.PENDIENTE,
        db_index=True,
    )
    intentos = models.PositiveSmallIntegerField(default=0)
    proximo_intento = models.DateTimeField(db_index=True)
    bloqueado_por = models.CharField(max_length=64, blank=True, default="")
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    resultado_tipo = models.CharField(max_length=32, blank=True, default="")
    resultado_id = models.BigIntegerField(null=True, blank=True)
    resultado_extra = models.JSONField(default=dict, blank=True)
    error_codigo = models.CharField(max_length=64, blank=True, default="")
    error_detalle = models.TextField(blank=True, default="")
    recibido_en = models.DateTimeField(auto_now_add=True)
    iniciado_en = models.DateTimeField(null=True, blank=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "integracion_mensaje"
        verbose_name = "Mensaje de integración"
        verbose_name_plural = "Mensajes de integración"
        constraints = [
            models.UniqueConstraint(
                fields=("cliente_id", "llave_idempotencia"),
                name="integracion_mensaje_cliente_idempotencia_uq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["estado", "proximo_intento"],
                name="integracion_msg_pend_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.operacion} {self.id} ({self.estado})"
