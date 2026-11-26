import pytest

from ewoa.agenda.constants import CitaOrigenChoices
from ewoa.agenda.errors.errores_agenda import AgendaConflictoConcurrenciaError
from ewoa.agenda.services.cita_service import AgendaCitaService


@pytest.mark.django_db
def test_doble_reserva_mismo_slot(agenda_cita_base, user):
    r1 = AgendaCitaService.crear(
        user=user,
        origen=CitaOrigenChoices.AGENDA,
        documento_identidad="1093000001",
        celular="3001112233",
        **agenda_cita_base,
    )
    assert r1["cita"].codigo.startswith("CITA-")
    assert r1["cita"].tercero_id is not None
    with pytest.raises(AgendaConflictoConcurrenciaError):
        AgendaCitaService.crear(
            user=user,
            origen=CitaOrigenChoices.AGENDA,
            **{
                **agenda_cita_base,
                "correo": "otro@example.com",
                "nombre": "Otro",
                "apellido": "Cliente",
                "documento_identidad": "1093000002",
                "celular": "3001112234",
            },
        )


@pytest.mark.django_db
def test_concurrencia_hilos(agenda_cita_base, user):
    AgendaCitaService.crear(
        user=user,
        origen=CitaOrigenChoices.AGENDA,
        documento_identidad="8001001",
        celular="3009990000",
        **agenda_cita_base,
    )
    with pytest.raises(AgendaConflictoConcurrenciaError):
        AgendaCitaService.crear(
            user=user,
            origen=CitaOrigenChoices.AGENDA,
            **{
                **agenda_cita_base,
                "correo": "dos@example.com",
                "documento_identidad": "8001002",
                "celular": "3009990000",
            },
        )
