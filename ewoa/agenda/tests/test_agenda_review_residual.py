"""
Casos abiertos del review (token, horario, cita inexistente).
"""

from datetime import timedelta

import pytest
from django.utils import translation

from ewoa.agenda.errors.errores_agenda import (
    AgendaCitaNoEncontradaError,
    AgendaFueraHorarioError,
    AgendaProfesionalSedeInvalidoError,
    AgendaTokenInvalidoError,
)
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.agenda.services.disponibilidad_service import AgendaDisponibilidadService
from ewoa.agenda.services.token_resolver import AgendaTokenResolver


def test_token_resolver_rechaza_vacio():
    with pytest.raises(AgendaTokenInvalidoError):
        AgendaTokenResolver.resolve("")


@pytest.mark.django_db
def test_validar_inicio_fuera_horario_apertura(agenda_base):
    inicio = agenda_base["inicio"].replace(hour=6, minute=0)
    fin = inicio + timedelta(hours=1)
    with pytest.raises(AgendaFueraHorarioError):
        AgendaDisponibilidadService.validar_inicio_para_reserva(
            bodega_id=agenda_base["bodega"].id,
            producto_id=agenda_base["producto"].id,
            inicio=inicio,
            fin=fin,
            vendedor_id=agenda_base["vendedor"].id,
        )


@pytest.mark.django_db
def test_detalle_cita_inexistente_404():
    with pytest.raises(AgendaCitaNoEncontradaError) as exc:
        AgendaCitaService.detalle(9_999_999)
    assert exc.value.detail["errors"][0]["code"] == "AGD_015"


def test_profesional_sede_invalido_codigo_agd_014():
    exc = AgendaProfesionalSedeInvalidoError()
    assert exc.detail["errors"][0]["code"] == "AGD_014"


def test_fuera_horario_i18n_en():
    with translation.override("en"):
        exc = AgendaFueraHorarioError()
        assert "business hours" in str(exc.detail["message"]).lower()
