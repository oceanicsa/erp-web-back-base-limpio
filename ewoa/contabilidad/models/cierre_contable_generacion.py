"""Tareas de generación (ejecución) de cierres contables."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


class CierreContableGeneracionEstado(models.TextChoices):
    PENDIENTE = "PENDIENTE", _("Pendiente")
    EN_EJECUCION = "EN_EJECUCION", _("En ejecución")
    COMPLETADO = "COMPLETADO", _("Completado")
    ERROR = "ERROR", _("Error")


@auditlog.register()
class CierreContableGeneracion(models.Model):
    """
    Seguimiento de la ejecución asíncrona de un cierre contable.

    Tabla: ctp_cierre_contable_generacion (BD empresa).
    """

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    cierre_contable = models.ForeignKey(
        "contabilidad.CierreContable",
        on_delete=models.CASCADE,
        related_name="generaciones",
        verbose_name=_("cierre contable"),
    )
    anio = models.PositiveIntegerField(_("año"))
    estado = models.CharField(
        max_length=20,
        choices=CierreContableGeneracionEstado.choices,
        default=CierreContableGeneracionEstado.PENDIENTE,
        verbose_name=_("estado"),
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="generaciones_cierre_contable",
        verbose_name=_("usuario"),
    )
    documento_ct = models.ForeignKey(
        "contabilidad.DocumentoCt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generaciones_cierre_contable",
        verbose_name=_("documento contable"),
    )
    error_codigo = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name=_("código de error"),
    )
    error_mensaje = models.TextField(
        blank=True,
        default="",
        verbose_name=_("mensaje de error"),
    )
    procesado_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("procesado en"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_cierre_contable_generacion"
        verbose_name = _("generación cierre contable")
        verbose_name_plural = _("generaciones cierres contables")
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["cierre_contable", "anio", "estado"],
                name="idx_ctp_cierre_gen_cierre_anio",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["cierre_contable", "anio"],
                condition=Q(estado=CierreContableGeneracionEstado.COMPLETADO),
                name="uq_ctp_cierre_gen_completado_cierre_anio",
            ),
            models.UniqueConstraint(
                fields=["cierre_contable", "anio"],
                condition=Q(
                    estado__in=[
                        CierreContableGeneracionEstado.PENDIENTE,
                        CierreContableGeneracionEstado.EN_EJECUCION,
                    ]
                ),
                name="uq_ctp_cierre_gen_activo_cierre_anio",
            ),
        ]

    def __str__(self) -> str:
        return f"Generación cierre {self.cierre_contable_id} / {self.anio}"
