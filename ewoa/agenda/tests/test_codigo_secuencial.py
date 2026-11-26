import pytest

from ewoa.agenda.constants import CitaOrigenChoices
from ewoa.agenda.services.cita_service import AgendaCitaService


@pytest.mark.django_db
def test_codigo_secuencial(agenda_cita_base, user):
    inicio = agenda_cita_base["inicio"]
    c1 = AgendaCitaService.crear(
        user=user,
        documento_identidad="9001",
        celular="300",
        **agenda_cita_base,
        origen=CitaOrigenChoices.AGENDA,
    )["cita"]
    inicio2 = inicio.replace(hour=inicio.hour + 2)
    base2 = {**agenda_cita_base, "inicio": inicio2, "correo": "dos@example.com"}
    c2 = AgendaCitaService.crear(
        user=user,
        documento_identidad="9002",
        celular="301",
        origen=CitaOrigenChoices.AGENDA,
        **base2,
    )["cita"]
    n1 = int(c1.codigo.split("-", 1)[1])
    n2 = int(c2.codigo.split("-", 1)[1])
    assert n2 == n1 + 1
