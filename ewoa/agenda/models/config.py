from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.agenda.models._tokens import nuevo_token_reserva
from ewoa.audit.registry import auditlog


@auditlog.register()
class AgendaConfig(models.Model):
    """
    Configuración única por tenant.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    facturar_desde_agenda = models.BooleanField(
        _("facturar desde agenda"),
        default=False,
    )
    tipo_documento = models.ForeignKey(
        to="inventory.TipoDocumento",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    pedir_profesional = models.BooleanField(_("pedir profesional"), default=False)
    cupos_simultaneos = models.PositiveSmallIntegerField(
        _("cupos simultáneos por sede"),
        default=1,
    )
    antelacion_reserva_horas = models.PositiveSmallIntegerField(default=2)
    antelacion_cancelar_horas = models.PositiveSmallIntegerField(default=2)
    antelacion_reprogramar_horas = models.PositiveSmallIntegerField(default=2)
    token_reserva_publico = models.CharField(
        _("token link reservas"),
        max_length=64,
        unique=True,
        default=nuevo_token_reserva,
    )
    nombre_negocio_link = models.CharField(
        max_length=200,
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = _("configuración agenda")
        verbose_name_plural = _("configuración agenda")

    def __str__(self) -> str:
        return "AgendaConfig"


@auditlog.register()
class AgendaServicioConfig(models.Model):
    producto = models.OneToOneField(
        to="inventory.Producto",
        on_delete=models.CASCADE,
        related_name="agenda_servicio",
    )
    duracion_minutos = models.PositiveSmallIntegerField(
        _("duración minutos"),
        default=30,
    )
    agendable = models.BooleanField(_("agendable"), default=False)

    class Meta:
        verbose_name = _("servicio agenda")
        verbose_name_plural = _("servicios agenda")
