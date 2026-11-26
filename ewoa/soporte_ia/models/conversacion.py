"""Sesiones de chat del agente de soporte."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class SoporteIaRolMensaje(models.TextChoices):
    USER = "user", _("Usuario")
    ASSISTANT = "assistant", _("Asistente")


class SoporteIaConversacion(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="soporte_ia_conversaciones",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cia_soporte_ia_conversacion"
        ordering = ("-updated_at", "-id")
        permissions = [
            ("use_agente_soporte", "Puede usar el agente de soporte IA"),
        ]

    def __str__(self) -> str:
        return f"Soporte #{self.pk}"


class SoporteIaMensaje(models.Model):
    conversacion = models.ForeignKey(
        SoporteIaConversacion,
        on_delete=models.CASCADE,
        related_name="mensajes",
    )
    rol = models.CharField(max_length=16, choices=SoporteIaRolMensaje.choices)
    contenido = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cia_soporte_ia_mensaje"
        ordering = ("created_at", "id")
