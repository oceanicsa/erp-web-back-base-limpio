"""Valores permitidos para concepto_compra en tipos de inventario."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class ConceptoCompraChoices(models.IntegerChoices):
    NINGUNO = 0, _("Ninguno")
    COMPRAS = 1, _("Compras")
    SERVICIOS = 2, _("Servicios")
    HONORARIOS = 3, _("Honorarios")
    ARRENDAMIENTOS = 4, _("Arrendamientos")
