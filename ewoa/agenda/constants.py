from django.db import models
from django.utils.translation import gettext_lazy as _

SLOT_STEP_MINUTES = 15
TZ_BOGOTA = "America/Bogota"


class CitaEstadoChoices(models.TextChoices):
    RESERVADA = "RESERVADA", _("Reservada")
    EN_ATENCION = "EN_ATENCION", _("En atención")
    PAGADA = "PAGADA", _("Pagada")
    ATENDIDA = "ATENDIDA", _("Atendida")
    NO_ASISTIO = "NO_ASISTIO", _("No asistió")
    CANCELADA = "CANCELADA", _("Cancelada")


CITA_ESTADOS_ACTIVOS = (
    CitaEstadoChoices.RESERVADA,
    CitaEstadoChoices.EN_ATENCION,
)

CITA_ESTADOS_TERMINALES = (
    CitaEstadoChoices.PAGADA,
    CitaEstadoChoices.ATENDIDA,
    CitaEstadoChoices.NO_ASISTIO,
    CitaEstadoChoices.CANCELADA,
)


class CitaOrigenChoices(models.TextChoices):
    AGENDA = "AGENDA", _("Agenda interna")
    LINK = "LINK", _("Link público")
