"""
Recordatorios y confirmación de agenda por correo.
"""

from datetime import timedelta
from unittest.mock import patch

import pytest

from ewoa.agenda.constants import CitaEstadoChoices
from ewoa.agenda.models import Cita
from ewoa.agenda.services.agenda_correo_notificacion_service import (
    AgendaCorreoNotificacionService,
)
from ewoa.agenda.services.time_utils import now_bogota
from ewoa.common.models.tercero import TerceroEmail
from ewoa.common.tests.factories import TerceroFactory

RUTA_ENVIO = "ewoa.agenda.services.agenda_correo_notificacion_service.enviar_correo"


def _cita_agenda(agenda_base, *, inicio, tercero, codigo: str) -> Cita:
    fin = inicio + timedelta(minutes=60)
    return Cita.objects.create(
        codigo=codigo,
        bodega=agenda_base["bodega"],
        vendedor=agenda_base["vendedor"],
        producto=agenda_base["producto"],
        tercero=tercero,
        documento_identidad=tercero.identificacion,
        celular="3001234567",
        inicio=inicio,
        fin=fin,
        estado=CitaEstadoChoices.RESERVADA,
        gestion_token=Cita.nuevo_gestion_token(),
    )


@pytest.mark.django_db
def test_enviar_recordatorio_marca_fecha(agenda_base):
    tercero = TerceroFactory()
    TerceroEmail.objects.create(tercero=tercero, email="cliente@example.com")
    inicio = now_bogota() + timedelta(minutes=60)
    cita = _cita_agenda(agenda_base, inicio=inicio, tercero=tercero, codigo="AG-001")

    with patch(RUTA_ENVIO, return_value={"ok": True}) as mock_mail:
        ok = AgendaCorreoNotificacionService.enviar_recordatorio(cita)

    assert ok is True
    cita.refresh_from_db()
    assert cita.recordatorio_enviado_at is not None
    mock_mail.assert_called_once()
    assert mock_mail.call_args[0][0] == ["cliente@example.com"]


@pytest.mark.django_db
def test_recordatorio_sin_correo_no_marca(agenda_base):
    tercero = TerceroFactory()
    inicio = now_bogota() + timedelta(minutes=60)
    cita = _cita_agenda(agenda_base, inicio=inicio, tercero=tercero, codigo="AG-002")

    ok = AgendaCorreoNotificacionService.enviar_recordatorio(cita)
    assert ok is False
    cita.refresh_from_db()
    assert cita.recordatorio_enviado_at is None


@pytest.mark.django_db
def test_debe_recordatorio_fuera_de_ventana(agenda_base):
    tercero = TerceroFactory()
    TerceroEmail.objects.create(tercero=tercero, email="otro@example.com")
    inicio = now_bogota() + timedelta(hours=5)
    cita = _cita_agenda(agenda_base, inicio=inicio, tercero=tercero, codigo="AG-003")

    assert AgendaCorreoNotificacionService.debe_recordatorio(cita) is False
