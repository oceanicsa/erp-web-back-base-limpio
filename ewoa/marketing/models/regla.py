"""Reglas que definen cuándo se dispara una campaña y qué cupón emite."""

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import (
    CanalCampaniaChoices,
    MarketingBaseModel,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)


class ReglaCampania(MarketingBaseModel):
    """
    Parámetros de una campaña automática.

    Según el tipo solo aplican algunos campos:
    - FECHA_ESPECIAL: envío masivo manual (no depende de fechas del cliente).
    - INACTIVIDAD: usa dias_inactividad.
    - VISITAS: usa visitas_requeridas.
    """

    nombre = models.CharField(
        _("nombre"),
        max_length=150,
        unique=True,
    )
    tipo = models.CharField(
        _("tipo"),
        max_length=20,
        choices=TipoCampaniaChoices.choices,
        db_index=True,
    )
    plantilla = models.ForeignKey(
        "marketing.PlantillaMensajeMarketing",
        on_delete=models.PROTECT,
        related_name="reglas",
        verbose_name=_("plantilla"),
    )
    activa = models.BooleanField(
        _("activa"),
        default=True,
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
    vigencia_cupon_dias = models.PositiveSmallIntegerField(
        _("vigencia del cupón en días"),
        default=7,
        validators=[MinValueValidator(1)],
    )
    dias_inactividad = models.PositiveSmallIntegerField(
        _("días de inactividad"),
        null=True,
        blank=True,
        help_text=_("Solo para campañas de tipo Te extrañamos."),
    )
    visitas_requeridas = models.PositiveSmallIntegerField(
        _("visitas requeridas"),
        null=True,
        blank=True,
        help_text=_("Solo para campañas de tipo Cupones por visitas."),
    )
    frecuencia_maxima_dias = models.PositiveSmallIntegerField(
        _("frecuencia máxima en días"),
        default=30,
        validators=[MinValueValidator(1)],
        help_text=_(
            "Mínimo de días entre dos envíos de esta campaña al mismo cliente."
        ),
    )
    limite_redenciones_cliente = models.PositiveSmallIntegerField(
        _("límite de redenciones por cliente"),
        null=True,
        blank=True,
        help_text=_(
            "Máximo de cupones de esta campaña que un cliente puede redimir. Vacío = sin límite."
        ),
    )
    segmento = models.ForeignKey(
        "marketing.SegmentoMarketing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reglas",
        verbose_name=_("segmento"),
        help_text=_("Si se define, solo aplica a clientes del segmento."),
    )
    canal = models.CharField(
        _("canal"),
        max_length=10,
        choices=CanalCampaniaChoices.choices,
        default=CanalCampaniaChoices.EMAIL,
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("regla de campaña")
        verbose_name_plural = _("reglas de campaña")
        db_table = "mkt_regla_campania"
        ordering = ["tipo", "nombre"]

    class MetaForm:
        fields = {
            "nombre": {"posicion": 1, "row": 1, "cols": 8},
            "tipo": {"posicion": 2, "row": 1, "cols": 4},
            "plantilla": {"posicion": 3, "row": 2, "cols": 8},
            "activa": {"posicion": 4, "row": 2, "cols": 4},
            "tipo_descuento": {"posicion": 5, "row": 3, "cols": 4},
            "valor_descuento": {"posicion": 6, "row": 3, "cols": 4},
            "vigencia_cupon_dias": {"posicion": 7, "row": 3, "cols": 4},
            "dias_inactividad": {"posicion": 8, "row": 4, "cols": 4},
            "visitas_requeridas": {"posicion": 9, "row": 4, "cols": 4},
            "frecuencia_maxima_dias": {"posicion": 10, "row": 4, "cols": 4},
            "limite_redenciones_cliente": {"posicion": 11, "row": 5, "cols": 4},
        }

    def __str__(self) -> str:
        return self.nombre

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_regla

        return columnas_regla()
