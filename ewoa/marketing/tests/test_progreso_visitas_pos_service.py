"""Progreso de visitas para POS."""

from unittest.mock import patch

import pytest

from ewoa.marketing.models.base import EstadoProgresoCuponChoices
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.progreso_cupon import ProgresoCuponVisita
from ewoa.marketing.services.progreso_visitas_pos_service import (
    resolver_progreso_visitas_pos,
)

pytestmark = pytest.mark.django_db

RUTA_DISPONIBILIDAD = (
    "ewoa.marketing.services.progreso_visitas_pos_service."
    "resolver_cupon_disponibilidad_pos"
)


def test_progreso_pos_sin_marketing(cliente):
    with patch(
        RUTA_DISPONIBILIDAD,
        return_value={"habilitado": False},
    ):
        resultado = resolver_progreso_visitas_pos(1, cliente.id)
    assert resultado == {"tercero": cliente.id, "programas": []}


def test_progreso_pos_programa_multiples_visitas(cliente):
    programa = ProgramaCuponVisita.objects.create(
        activo=True,
        visitas_requeridas=5,
        nombre="Fidelidad 5",
        beneficio="15% descuento",
        valor_descuento=15,
    )
    ProgresoCuponVisita.objects.create(
        programa=programa,
        tercero=cliente,
        visitas_acumuladas=1,
        estado=EstadoProgresoCuponChoices.EN_PROGRESO,
    )
    with patch(
        RUTA_DISPONIBILIDAD,
        return_value={"habilitado": True},
    ):
        resultado = resolver_progreso_visitas_pos(1, cliente.id)

    assert len(resultado["programas"]) == 1
    item = resultado["programas"][0]
    assert item["programa_nombre"] == "Fidelidad 5"
    assert item["visitas_acumuladas"] == 1
    assert item["visitas_requeridas"] == 5


def test_progreso_pos_ignora_programa_una_visita(cliente):
    ProgramaCuponVisita.objects.create(
        activo=True,
        visitas_requeridas=1,
        nombre="Una visita",
        beneficio="10% descuento",
        valor_descuento=10,
    )
    with patch(
        RUTA_DISPONIBILIDAD,
        return_value={"habilitado": True},
    ):
        resultado = resolver_progreso_visitas_pos(1, cliente.id)
    assert resultado["programas"] == []
