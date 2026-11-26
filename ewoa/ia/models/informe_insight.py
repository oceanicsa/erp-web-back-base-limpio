"""Historial de análisis IA sobre informes ya generados (HU informes)."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class IaInformeInsight(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ia_informe_insights",
        verbose_name=_("usuario"),
    )
    informe_codigo = models.CharField(
        _("código informe"),
        max_length=120,
    )
    informe_titulo = models.CharField(
        _("título informe"),
        max_length=255,
    )
    filtros_resumen = models.TextField(
        _("resumen filtros"),
        blank=True,
        default="",
    )
    retroalimentacion = models.TextField(_("retroalimentación"))
    acciones = models.JSONField(_("acciones recomendadas"), default=list)
    resumen_corto = models.TextField(
        _("resumen para copiar"),
        blank=True,
        default="",
    )
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    created_at = models.DateTimeField(_("fecha"), auto_now_add=True)

    class Meta:
        app_label = "ia"
        verbose_name = _("insight informe IA")
        verbose_name_plural = _("insights informes IA")
        db_table = "cia_informe_insight"
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=["usuario", "-created_at"],
                name="cia_informe_insight_user_dt",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.informe_codigo} ({self.usuario_id})"
