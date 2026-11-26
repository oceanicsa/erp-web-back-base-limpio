"""Registro auditable de consultas y acciones del agente IA."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class IaCanal(models.TextChoices):
    ERP = "erp", _("ERP")
    WHATSAPP = "whatsapp", _("WhatsApp")
    CORREO = "correo", _("Correo")


class IaActionType(models.TextChoices):
    SQL = "sql", _("Consulta SQL")
    DASHBOARD = "dashboard", _("Dashboard")
    REPORT = "report", _("Informe")
    DOCUMENTO = "documento", _("Documento")
    CHAT = "chat", _("Chat sin ejecución")
    CLARIFY = "clarify", _("Aclaración")
    LECTURA_FACTURA = "lectura_factura", _("Lectura factura OCR")
    LECTURA_EXTRACTO = "lectura_extracto", _("Lectura extracto bancario")
    INFORME_ANALISIS = "informe_analisis", _("Análisis IA sobre informe")


class IaConsultaAuditoria(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ia_consultas_auditoria",
        verbose_name=_("usuario"),
    )
    conversacion = models.ForeignKey(
        "ia.IaConversacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="auditorias",
        verbose_name=_("conversación"),
    )
    mensaje = models.ForeignKey(
        "ia.IaMensaje",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="auditorias",
        verbose_name=_("mensaje"),
    )
    canal = models.CharField(
        _("canal"),
        max_length=16,
        choices=IaCanal.choices,
        default=IaCanal.ERP,
    )
    action_type = models.CharField(
        _("tipo de acción"),
        max_length=32,
        choices=IaActionType.choices,
        default=IaActionType.CHAT,
    )
    pregunta = models.TextField(_("pregunta"), blank=True, default="")
    sql_ejecutado = models.TextField(_("SQL ejecutado"), blank=True, default="")
    filas_devueltas = models.PositiveIntegerField(
        _("filas devueltas"), null=True, blank=True
    )
    resultado_resumen = models.TextField(_("resumen resultado"), blank=True, default="")
    error_message = models.TextField(_("error"), blank=True, default="")
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    created_at = models.DateTimeField(_("fecha"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado"), auto_now=True)

    class Meta:
        app_label = "ia"
        verbose_name = _("auditoría consulta IA")
        verbose_name_plural = _("auditorías consultas IA")
        db_table = "cia_consulta_auditoria"
        ordering = ("-id",)
        indexes = [
            models.Index(
                fields=["created_at", "action_type"],
                name="cia_audit_created_action_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.action_type} ({self.canal}) {self.created_at:%Y-%m-%d %H:%M}"
