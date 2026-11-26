"""Configuración del agente IA por empresa (BD tenant)."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class IaConfiguracionEmpresa(models.Model):
    """
    Una fila por BD de empresa: contexto de negocio y usuarios con acceso al chat.
    La activación contractual y el cupo mensual se gestionan desde admin (fase admin).
    """

    contexto_negocio = models.TextField(
        _("contexto de negocio"),
        max_length=750,
        blank=True,
        default="",
        help_text=_(
            "Descripción del negocio para contextualizar preguntas (máx. 750 caracteres)."
        ),
    )
    habilitado_empresa = models.BooleanField(
        _("IA habilitada en la empresa"),
        default=True,
        help_text=_("Debe activarse desde soporte/admin cuando el plan lo incluye."),
    )
    usuarios_habilitados_ids = models.JSONField(
        _("IDs de usuarios con acceso"),
        default=list,
        blank=True,
        help_text=_(
            "Lista de IDs de usuario con permiso de uso. Vacía = nadie (HU-007)."
        ),
    )
    updated_at = models.DateTimeField(_("actualizado"), auto_now=True)

    class Meta:
        app_label = "ia"
        verbose_name = _("configuración IA empresa")
        verbose_name_plural = _("configuraciones IA empresa")
        db_table = "cia_configuracion_empresa"
        permissions = [
            (
                "manage_configuracion",
                _("Puede gestionar la configuración de OceanicIA de la empresa"),
            ),
        ]

    def __str__(self) -> str:
        return f"Config IA empresa (habilitada={self.habilitado_empresa})"
