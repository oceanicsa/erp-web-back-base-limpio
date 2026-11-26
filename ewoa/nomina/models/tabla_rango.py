import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class TablaRangoLey(TimestampedModel):
    class Codigo(models.TextChoices):
        FSP = "FSP", _("Fondo de solidaridad pensional")
        RETENCION = "RETENCION", _("Retención en la fuente art. 383")
        SALUD_PENSIONADO = (
            "SALUD_PENSIONADO",
            _("Salud del cotizante pensionado"),
        )

    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(
        _("código"), max_length=40, choices=Codigo.choices, db_index=True
    )
    fecha = models.DateField(_("fecha de vigencia"), db_index=True)
    cant_smmlv = models.DecimalField(
        _("desde (SMMLV)"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0"))],
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("rango de ley")
        verbose_name_plural = _("rangos de ley")
        ordering = ["codigo", "-fecha", "cant_smmlv"]
        db_table = "nop_tabla_rango"
        constraints = [
            models.UniqueConstraint(
                fields=["codigo", "fecha", "cant_smmlv"],
                name="nop_tabla_rango_codigo_fecha_umbral_uniq",
            )
        ]

    def __str__(self) -> str:
        return (
            f"{self.codigo} {self.fecha} ≥{self.cant_smmlv} SMMLV = {self.porcentaje}%"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "codigo": {
                "posicion": 1,
                "row": 1,
                "cols": 3,
                "required": True,
                "incluir_choices": True,
            },
            "fecha": {"posicion": 2, "row": 1, "cols": 3, "required": True},
            "cant_smmlv": {
                "posicion": 3,
                "row": 1,
                "cols": 3,
                "required": True,
                "min": 0,
            },
            "porcentaje": {
                "posicion": 4,
                "row": 1,
                "cols": 3,
                "required": True,
                "min": 0,
            },
            "activo": {"posicion": 5, "row": 2, "cols": 4},
        }
