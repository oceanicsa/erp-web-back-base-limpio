from __future__ import annotations

import pytest

from ewoa.agenda.constants import CitaEstadoChoices
from ewoa.agenda.errors.errores_agenda import (
    AgendaCitaTerminalError,
    AgendaNoAsistioAntesInicioError,
)
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.inventory.tests.factories import DocumentoFactory


@pytest.mark.django_db
def test_no_asistio_solo_despues_inicio(agenda_cita_base, user):
    config = AgendaConfigService.get_or_create()
    config.antelacion_cancelar_horas = 0
    config.save()
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad="123",
        celular="300",
        **agenda_cita_base,
    )
    cita_id = resultado["cita"].id
    with pytest.raises(AgendaNoAsistioAntesInicioError):
        AgendaCitaService.marcar_no_asistio(cita_id)


@pytest.mark.django_db
def test_estado_terminal_no_reprogramar(agenda_cita_base, agenda_base, user):
    config = AgendaConfigService.get_or_create()
    config.antelacion_cancelar_horas = 0
    config.save()
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad="456",
        celular="301",
        **agenda_cita_base,
    )
    cita = resultado["cita"]
    cita.estado = CitaEstadoChoices.CANCELADA
    cita.save(update_fields=["estado"])
    with pytest.raises(AgendaCitaTerminalError):
        AgendaCitaService.reprogramar(
            cita.id,
            inicio=agenda_base["inicio"],
            vendedor_id=agenda_base["vendedor"].id,
        )


@pytest.mark.django_db
def test_marcar_atendida_y_pagada(agenda_cita_base, user):
    base1 = {**agenda_cita_base, "correo": "ocho@example.com"}
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad="789",
        celular="302",
        **base1,
    )
    cita_id = resultado["cita"].id
    atendida = AgendaCitaService.marcar_atendida(cita_id)
    assert atendida.estado == CitaEstadoChoices.ATENDIDA

    base2 = {**agenda_cita_base, "correo": "nueve@example.com"}
    resultado2 = AgendaCitaService.crear(
        user=user,
        documento_identidad="790",
        celular="303",
        **base2,
    )
    doc = DocumentoFactory()
    cita2 = AgendaCitaService.marcar_pagada(resultado2["cita"].id, documento_id=doc.id)
    assert cita2.estado == CitaEstadoChoices.PAGADA
    assert cita2.documento_id == doc.id


@pytest.mark.django_db
def test_no_asistio_despues_inicio(agenda_cita_base, user, monkeypatch):
    inicio = agenda_cita_base["inicio"]
    monkeypatch.setattr(
        "ewoa.agenda.services.cita_service.now_bogota",
        lambda: inicio,
    )
    payload = {**agenda_cita_base, "inicio": inicio}
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad="991",
        celular="304",
        **payload,
    )
    later = inicio
    monkeypatch.setattr(
        "ewoa.agenda.services.cita_service.now_bogota",
        lambda: later,
    )
    cita = AgendaCitaService.marcar_no_asistio(resultado["cita"].id)
    assert cita.estado == CitaEstadoChoices.NO_ASISTIO
