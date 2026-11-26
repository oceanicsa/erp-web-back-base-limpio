import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class DiaFestivo(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    fecha = models.DateField(_("fecha"), unique=True, db_index=True)
    descripcion = models.CharField(_("descripción"), max_length=300)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("día festivo")
        verbose_name_plural = _("días festivos")
        ordering = ["fecha"]
        db_table = "nop_dia_festivo"

    def __str__(self) -> str:
        return f"{self.fecha} {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "fecha": {"posicion": 1, "row": 1, "cols": 4, "required": True},
            "descripcion": {"posicion": 2, "row": 1, "cols": 8, "required": True},
            "activo": {"posicion": 3, "row": 2, "cols": 4},
        }
