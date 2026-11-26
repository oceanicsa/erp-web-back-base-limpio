# pylint: disable=duplicate-code
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class DotacionEntrega(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="dotaciones",
    )
    fecha = models.DateField(_("fecha"))
    descripcion = models.CharField(_("descripción"), max_length=300)
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("entrega de dotación")
        verbose_name_plural = _("entregas de dotación")
        ordering = ["-fecha", "-id"]
        db_table = "nop_dotacion_entrega"

    def __str__(self) -> str:
        return f"{self.empleado_id} {self.fecha} {self.descripcion}"
