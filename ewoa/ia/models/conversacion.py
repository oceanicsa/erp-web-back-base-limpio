"""Sesiones de chat y mensajes del agente IA."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class IaModuloActivo(models.TextChoices):
    """Puntos de entrada del ERP (9 puntos / módulos principales)."""

    GENERAL = "general", _("General")
    FACTURACION = "facturacion", _("Facturación")
    INVENTARIO = "inventario", _("Inventario")
    CONTABILIDAD = "contabilidad", _("Contabilidad")
    CXC = "cxc", _("CxC")
    CXP = "cxp", _("CxP")
    POS = "pos", _("POS")
    NOMINA = "nomina", _("Nómina")
    REPORTES = "reportes", _("Reportes")


class IaRolMensaje(models.TextChoices):
    USER = "user", _("Usuario")
    ASSISTANT = "assistant", _("Asistente")
    SYSTEM = "system", _("Sistema")


class IaConversacion(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ia_conversaciones",
        verbose_name=_("usuario"),
    )
    modulo_activo = models.CharField(
        _("módulo activo"),
        max_length=32,
        choices=IaModuloActivo.choices,
        default=IaModuloActivo.GENERAL,
    )
    titulo = models.CharField(_("título"), max_length=200, blank=True, default="")
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado"), auto_now=True)

    class Meta:
        app_label = "ia"
        verbose_name = _("conversación IA")
        verbose_name_plural = _("conversaciones IA")
        db_table = "cia_conversacion"
        ordering = (
            "-updated_at",
            "-id",
        )
        permissions = [
            ("use_agente_ia", "Puede usar el agente de IA Oceanic"),
        ]

    def __str__(self) -> str:
        titulo = self.titulo or f"Chat #{self.pk}"
        return f"{titulo} ({self.modulo_activo})"


class IaMensaje(models.Model):
    conversacion = models.ForeignKey(
        IaConversacion,
        on_delete=models.CASCADE,
        related_name="mensajes",
        verbose_name=_("conversación"),
    )
    rol = models.CharField(
        _("rol"),
        max_length=16,
        choices=IaRolMensaje.choices,
    )
    contenido = models.TextField(_("contenido"))
    metadata = models.JSONField(
        _("metadata"),
        default=dict,
        blank=True,
        help_text=_("SQL propuesto, acción, parámetros de informe, etc."),
    )
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)

    class Meta:
        app_label = "ia"
        verbose_name = _("mensaje IA")
        verbose_name_plural = _("mensajes IA")
        db_table = "cia_mensaje"
        ordering = ("created_at", "id")

    def __str__(self) -> str:
        preview = (self.contenido or "")[:60]
        return f"{self.rol}: {preview}"
