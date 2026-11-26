"""
Histórico persistente de eventos de cola (outbox) — HU-CTB-002.

Vive en la BD tenant (una fila por empresa). Redis transporta; esta tabla recuerda.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _


class EstadoEventoColaChoices(models.IntegerChoices):
    PENDIENTE_PUBLICAR = 0, _("Pendiente publicar")
    PUBLICADO = 1, _("Publicado en cola")
    PROCESANDO = 2, _("Procesando")
    COMPLETADO = 3, _("Completado")
    ERROR = 4, _("Error")
    PUBLICACION_FALLIDA = 5, _("Fallo publicación Redis")


class EventoCola(models.Model):
    """
    Registro durable de un evento publicado o pendiente de publicar.

    ``dominio`` agrupa por área (contabilidad, notificaciones, …).
    ``origen`` identifica el módulo emisor (inventory, cxc, pos, …).
    """

    dominio = models.CharField(
        _("dominio"),
        max_length=64,
        db_index=True,
        help_text=_("Área de negocio: contabilidad, notificaciones, etc."),
    )
    event_type = models.CharField(_("tipo de evento"), max_length=128, db_index=True)
    tenant_id = models.PositiveIntegerField(_("empresa (id)"), db_index=True)
    correlation_id = models.CharField(_("id correlación"), max_length=128)
    stream = models.CharField(_("stream Redis"), max_length=255)
    payload = models.JSONField(_("payload mínimo"), default=dict, blank=True)
    origen = models.CharField(
        _("origen"),
        max_length=32,
        blank=True,
        default="",
        db_index=True,
        help_text=_("Módulo emisor: inventory, cxc, cxp, pos, …"),
    )
    referencia_id = models.BigIntegerField(
        _("id referencia"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Id del agregado origen (ej. documento_id)."),
    )
    estado = models.PositiveSmallIntegerField(
        _("estado"),
        choices=EstadoEventoColaChoices.choices,
        default=EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
        db_index=True,
    )
    intentos = models.PositiveSmallIntegerField(_("intentos consumo"), default=0)
    redis_message_id = models.CharField(
        _("id mensaje Redis"),
        max_length=64,
        blank=True,
        default="",
    )
    ultimo_error = models.TextField(_("último error"), blank=True, default="")
    publicado_en = models.DateTimeField(_("publicado en"), null=True, blank=True)
    procesado_en = models.DateTimeField(_("procesado en"), null=True, blank=True)
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "core"
        db_table = "core_evento_cola"
        verbose_name = _("evento de cola")
        verbose_name_plural = _("eventos de cola")
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant_id", "correlation_id"),
                name="core_evento_cola_tenant_correlation_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("dominio", "estado", "created_at"),
                name="core_evtcola_dom_est_cre_idx",
            ),
            models.Index(
                fields=("origen", "referencia_id"),
                name="core_evtcola_orig_ref_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.dominio}/{self.event_type} "
            f"tenant={self.tenant_id} corr={self.correlation_id} "
            f"estado={self.get_estado_display()}"
        )
