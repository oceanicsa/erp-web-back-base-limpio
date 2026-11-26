"""Modulo que provee los modelos de referencias y items."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class TablaGenerica(models.Model):
    """modelo de un insumo que puede ser parte de cada consecutivo."""

    descripcion = models.CharField(max_length=200, unique=True)

    def save(self, *args, **kwargs):
        self.descripcion = self.descripcion.upper()
        return super(TablaGenerica, self).save(*args, **kwargs)

    class Meta:
        verbose_name = "Tabla Genérica"
        verbose_name_plural = "Tabla Genérica"

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.descripcion}"


def validate_min_value_or_null(value):
    if value is not None and value < Decimal("0.01"):
        raise ValidationError(
            _("El valor debe ser mayor o igual a 0.01 o puede ser nulo.")
        )
