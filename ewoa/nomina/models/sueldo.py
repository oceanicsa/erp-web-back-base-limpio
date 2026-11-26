from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class SueldoEmpleado(TimestampedModel):
    contrato = models.ForeignKey(
        "nomina.ContratoEmpleado",
        on_delete=models.PROTECT,
        verbose_name=_("contrato"),
        related_name="sueldos",
    )
    fecha = models.DateField(_("fecha"))
    basico = models.DecimalField(
        _("básico"),
        max_digits=18,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("sueldo de empleado")
        verbose_name_plural = _("sueldos de empleado")
        ordering = ["-fecha", "-id"]
        db_table = "nop_sueldo_empleado"

    def __str__(self):
        return f"{self.contrato.numero_contrato} {self.fecha} {self.basico}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "contrato": {"posicion": 1, "row": 1, "cols": 4},
            "fecha": {"posicion": 2, "row": 1, "cols": 4},
            "basico": {"posicion": 3, "row": 1, "cols": 4},
        }
