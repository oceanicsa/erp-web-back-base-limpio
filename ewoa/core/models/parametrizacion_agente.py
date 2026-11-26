"""Sesión conversacional del agente de parametrización inicial."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class EstadoParametrizacionAgente(models.TextChoices):
    EN_CURSO = "en_curso", _("En curso")
    FINALIZADA = "finalizada", _("Finalizada")


class RolParametrizacionAgente(models.TextChoices):
    USER = "user", _("Usuario")
    ASSISTANT = "assistant", _("Asistente")


class ParametrizacionAgenteSesion(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="parametrizacion_agente_sesiones",
        verbose_name=_("usuario"),
    )
    estado = models.CharField(
        _("estado"),
        max_length=16,
        choices=EstadoParametrizacionAgente.choices,
        default=EstadoParametrizacionAgente.EN_CURSO,
    )
    slots = models.JSONField(_("slots"), default=dict, blank=True)
    interacciones_usadas = models.PositiveIntegerField(
        _("interacciones usadas"),
        default=0,
    )
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado"), auto_now=True)

    class Meta:
        app_label = "core"
        verbose_name = _("sesión agente parametrización")
        verbose_name_plural = _("sesiones agente parametrización")
        db_table = "core_parametrizacion_agente_sesion"
        ordering = ("-updated_at", "-id")
        indexes = [
            models.Index(fields=["usuario", "estado"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario"],
                condition=models.Q(estado=EstadoParametrizacionAgente.EN_CURSO),
                name="uniq_par_ag_sesion_en_curso_por_usuario",
            ),
        ]

    def __str__(self) -> str:
        return f"Parametrización agente #{self.pk} ({self.estado})"


class ParametrizacionAgenteMensaje(models.Model):
    sesion = models.ForeignKey(
        ParametrizacionAgenteSesion,
        on_delete=models.CASCADE,
        related_name="mensajes",
        verbose_name=_("sesión"),
    )
    rol = models.CharField(
        _("rol"),
        max_length=16,
        choices=RolParametrizacionAgente.choices,
    )
    contenido = models.TextField(_("contenido"))
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)

    class Meta:
        app_label = "core"
        verbose_name = _("mensaje agente parametrización")
        verbose_name_plural = _("mensajes agente parametrización")
        db_table = "core_parametrizacion_agente_mensaje"
        ordering = ("id",)

    def __str__(self) -> str:
        return f"{self.rol} #{self.pk}"
