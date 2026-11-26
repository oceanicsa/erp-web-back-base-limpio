"""Constantes del módulo Separados (documento de compromiso de venta)."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class EstadoSeparadoChoices(models.IntegerChoices):
    """Estados del ciclo de vida de un documento clase Separado."""

    ACTIVO = 1, _("Activo")
    COMPLETADO = 2, _("Completado")
    FACTURADO = 3, _("Facturado")
    CANCELADO = 4, _("Cancelado")
    VENCIDO = 5, _("Vencido")


class EstadoInventarioCompromisoChoices(models.TextChoices):
    ACTIVO = "A", _("Activo")
    LIBERADO = "L", _("Liberado")
    CONSUMIDO = "C", _("Consumido (facturado)")


class MotivoLiberacionCompromisoChoices(models.TextChoices):
    ANULACION = "ANUL", _("Anulación del separado")
    VENCIMIENTO = "VENC", _("Vencimiento")
    CANCELACION = "CANC", _("Cancelación")
    FACTURACION = "FACT", _("Conversión a factura de venta")
