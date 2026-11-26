"""
I18n errores API módulo Agenda.
"""

from django.utils import translation

from ewoa.agenda.errors.errores_agenda import (
    AgendaAceptaDatosRequeridoError,
    AgendaConflictoConcurrenciaError,
    AgendaFacturacionInactivaError,
    AgendaFueraHorarioError,
    AgendaProfesionalRequeridoError,
    AgendaProfesionalSedeInvalidoError,
    AgendaServicioNoAgendableError,
    AgendaTokenInvalidoError,
)


def test_agenda_conflicto_slot_en():
    with translation.override("en"):
        exc = AgendaConflictoConcurrenciaError()
        assert "booked" in str(exc.detail["message"]).lower()
        assert exc.detail["errors"][0]["code"] == "AGD_008"


def test_agenda_servicio_no_agendable_en():
    with translation.override("en"):
        exc = AgendaServicioNoAgendableError()
        sol = str(exc.detail["errors"][0]["solution"])
        assert "schedule" in sol.lower()


def test_agenda_profesional_requerido_en():
    with translation.override("en"):
        exc = AgendaProfesionalRequeridoError()
        assert "professional" in str(exc.detail["message"]).lower()


def test_agenda_token_invalido_en():
    with translation.override("en"):
        exc = AgendaTokenInvalidoError()
        msg = str(exc.detail["message"]).lower()
        assert "booking" in msg or "link" in msg


def test_agenda_facturacion_inactiva_en():
    with translation.override("en"):
        exc = AgendaFacturacionInactivaError()
    assert exc.detail["errors"][0]["code"] == "AGD_009"


def test_agenda_acepta_datos_en():
    with translation.override("en"):
        exc = AgendaAceptaDatosRequeridoError()
        assert "personal data" in str(exc.detail["message"]).lower()


def test_agenda_fuera_horario_en():
    with translation.override("en"):
        exc = AgendaFueraHorarioError()
        assert exc.detail["errors"][0]["code"] == "AGD_003"


def test_agenda_profesional_sede_en():
    with translation.override("en"):
        exc = AgendaProfesionalSedeInvalidoError()
        assert exc.detail["errors"][0]["code"] == "AGD_014"
        assert "location" in str(exc.detail["message"]).lower()
