from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog

# pylint: disable=duplicate-code


@auditlog.register()
class AgendaBodegaConfig(models.Model):
    """
    Punto de agenda: una bodega de inventario con horario y profesionales.
    """

    bodega = models.OneToOneField(
        to="inventory.Bodega",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="agenda_config",
    )
    activa = models.BooleanField(default=True)

    class Meta:
        verbose_name = _("bodega agenda")
        verbose_name_plural = _("bodegas agenda")


class AgendaHorarioDia(models.Model):
    """
    Día semana: 0=lunes … 6=domingo.
    """

    bodega = models.ForeignKey(
        to="inventory.Bodega",
        on_delete=models.CASCADE,
        related_name="agenda_horarios",
        null=True,
        blank=True,
    )
    dia_semana = models.PositiveSmallIntegerField()
    cerrado = models.BooleanField(default=False)
    hora_apertura = models.TimeField(null=True, blank=True)
    hora_cierre = models.TimeField(null=True, blank=True)
    descanso_inicio = models.TimeField(null=True, blank=True)
    descanso_fin = models.TimeField(null=True, blank=True)

    class Meta:
        unique_together = (("bodega", "dia_semana"),)
        ordering = ("dia_semana",)


class AgendaVendedorBodega(models.Model):
    bodega = models.ForeignKey(
        to="inventory.Bodega",
        on_delete=models.CASCADE,
        related_name="agenda_vendedores",
        null=True,
        blank=True,
    )
    vendedor = models.ForeignKey(
        to="common.Vendedores",
        on_delete=models.PROTECT,
        related_name="+",
    )
    activo = models.BooleanField(default=True)

    class Meta:
        unique_together = (("bodega", "vendedor"),)
