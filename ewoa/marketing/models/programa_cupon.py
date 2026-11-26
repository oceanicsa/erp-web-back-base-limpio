"""Programa de cupones por visitas (definición del beneficio)."""

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel, TipoDescuentoChoices


class ProgramaCuponVisita(MarketingBaseModel):
    """Reglas de fidelización: N visitas → beneficio + cupón redimible."""

    nombre = models.CharField(_("nombre"), max_length=150, unique=True)
    visitas_requeridas = models.PositiveSmallIntegerField(
        _("visitas requeridas"),
        validators=[MinValueValidator(1)],
    )
    beneficio = models.CharField(
        _("beneficio"),
        max_length=255,
        help_text=_("Descripción legible del beneficio, ej.: 15% de descuento."),
    )
    tipo_descuento = models.CharField(
        _("tipo de descuento"),
        max_length=20,
        choices=TipoDescuentoChoices.choices,
        default=TipoDescuentoChoices.PORCENTAJE,
    )
    valor_descuento = models.DecimalField(
        _("valor del descuento"),
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    registro_automatico = models.BooleanField(
        _("registro automático"),
        default=True,
        help_text=_(
            "Automático: cada venta registra visita. Manual: el equipo la registra."
        ),
    )
    activo = models.BooleanField(_("activo"), default=True)
    vigencia_cupon_dias = models.PositiveSmallIntegerField(
        _("vigencia del cupón en días"),
        default=7,
        validators=[MinValueValidator(1)],
    )
    plantilla = models.ForeignKey(
        "marketing.PlantillaMensajeMarketing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="programas_cupon_visita",
        verbose_name=_("plantilla de correo"),
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("programa de cupón por visitas")
        verbose_name_plural = _("programas de cupones por visitas")
        db_table = "mkt_programa_cupon_visita"
        ordering = ["nombre"]

    def __str__(self) -> str:
        return self.nombre

    @property
    def display_name(self) -> str:
        return str(self)
