"""Configuración general del módulo Servicio al Cliente (una fila por empresa)."""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel

CONFIGURACION_ID = 1


class ConfiguracionMarketing(MarketingBaseModel):
    """
    Ajustes de la empresa para campañas automáticas.

    Es un singleton: siempre se trabaja con la fila de id=CONFIGURACION_ID.
    """

    remitente_email = models.EmailField(
        _("correo remitente"),
        blank=True,
        help_text=_("Debe estar verificado en el proveedor de correo."),
    )
    remitente_nombre = models.CharField(
        _("nombre del remitente"),
        max_length=100,
        blank=True,
    )
    hora_envio = models.PositiveSmallIntegerField(
        _("hora de envío"),
        default=9,
        validators=[MinValueValidator(0), MaxValueValidator(23)],
        help_text=_("Hora local en la que se despachan las campañas del día."),
    )
    tope_diario_correos = models.PositiveIntegerField(
        _("tope diario de correos"),
        null=True,
        blank=True,
        help_text=_(
            "Freno propio de la empresa. Vacío = aplica el tope diario del sistema."
        ),
    )
    texto_legal_baja = models.TextField(
        _("texto legal de baja"),
        blank=True,
        help_text=_("Aparece en el pie de todos los correos de campaña."),
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("configuración de servicio al cliente")
        verbose_name_plural = _("configuraciones de servicio al cliente")
        db_table = "mkt_configuracion"
        permissions = [
            ("marketing_enviar", "Ejecutar campañas de servicio al cliente"),
            ("marketing_export", "Exportar reportes de servicio al cliente"),
        ]

    def __str__(self) -> str:
        return f"Configuración de servicio al cliente ({self.remitente_email or 'sin remitente'})"

    def save(self, *args, **kwargs):
        self.pk = CONFIGURACION_ID
        super().save(*args, **kwargs)

    @classmethod
    def obtener(cls) -> "ConfiguracionMarketing":
        """Devuelve la configuración de la empresa, creándola con valores base."""
        configuracion, _creada = cls.objects.get_or_create(pk=CONFIGURACION_ID)
        return configuracion
