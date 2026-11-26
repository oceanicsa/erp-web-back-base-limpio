"""Plantillas de mensaje editables por la empresa."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import MarketingBaseModel, TipoCampaniaChoices

VARIABLES_DISPONIBLES = (
    "cliente",
    "empresa",
    "visitas",
    "dias_inactividad",
)


class PlantillaMensajeMarketing(MarketingBaseModel):
    """Asunto y cuerpo de un correo de campaña, con variables tipo {{cliente}}."""

    codigo = models.SlugField(
        _("código"),
        max_length=50,
        unique=True,
    )
    nombre = models.CharField(
        _("nombre"),
        max_length=150,
    )
    tipo_campania = models.CharField(
        _("tipo de campaña"),
        max_length=20,
        choices=TipoCampaniaChoices.choices,
        db_index=True,
    )
    asunto = models.CharField(
        _("asunto"),
        max_length=200,
    )
    cuerpo = models.TextField(
        _("cuerpo"),
        help_text=_(
            "Texto del correo. Variables disponibles: "
            + ", ".join("{{%s}}" % v for v in VARIABLES_DISPONIBLES)
        ),
    )
    activa = models.BooleanField(
        _("activa"),
        default=True,
    )
    color_primario = models.CharField(
        _("color primario"),
        max_length=7,
        default="#FF6F28",
        help_text=_("Color hexadecimal de la plantilla (ej: #FF6F28)."),
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("plantilla de mensaje")
        verbose_name_plural = _("plantillas de mensaje")
        db_table = "mkt_plantilla_mensaje"
        ordering = ["tipo_campania", "nombre"]

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4},
            "nombre": {"posicion": 2, "row": 1, "cols": 8},
            "tipo_campania": {"posicion": 3, "row": 2, "cols": 6},
            "activa": {"posicion": 4, "row": 2, "cols": 6},
            "color_primario": {"posicion": 5, "row": 2, "cols": 6},
            "asunto": {"posicion": 6, "row": 3, "cols": 12},
            "cuerpo": {"posicion": 7, "row": 4, "cols": 12},
        }

    def __str__(self) -> str:
        return self.nombre

    @classmethod
    def obtener_columnas_exportar(cls):
        from ewoa.marketing.export_columns import columnas_plantilla

        return columnas_plantilla()

    @property
    def display_name(self) -> str:
        return str(self)
