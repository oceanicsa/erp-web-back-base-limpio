"""Bandeja de salida (webhooks) por empresa."""

from __future__ import annotations

import uuid

from django.db import models


class EstadoEntregaIntegracion(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    ENVIADO = "enviado", "Enviado"
    FALLIDO = "fallido", "Fallido"


class IntegracionEvento(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mensaje = models.ForeignKey(
        "integraciones.IntegracionMensaje",
        on_delete=models.CASCADE,
        related_name="eventos",
    )
    tipo = models.CharField(max_length=64, db_index=True)
    cuerpo = models.JSONField(default=dict)
    estado_entrega = models.CharField(
        max_length=20,
        choices=EstadoEntregaIntegracion.choices,
        default=EstadoEntregaIntegracion.PENDIENTE,
        db_index=True,
    )
    intentos = models.PositiveSmallIntegerField(default=0)
    proximo_intento = models.DateTimeField(db_index=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    entregado_en = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "integracion_evento"
        verbose_name = "Evento de integración"
        verbose_name_plural = "Eventos de integración"
        indexes = [
            models.Index(
                fields=["estado_entrega", "proximo_intento"],
                name="integracion_evt_pend_idx",
            ),
        ]
