"""Disponibilidad de cupones marketing para POS."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.services.cupon_disponibilidad_pos_service import (
    resolver_cupon_disponibilidad_pos,
)
from ewoa.marketing.services.marketing_cupo_service import CupoMarketing
from ewoa.marketing.tests.factories import ReglaCampaniaFactory

pytestmark = pytest.mark.django_db

RUTA_CUPO = (
    "ewoa.marketing.services.cupon_disponibilidad_pos_service.obtener_cupo_marketing"
)


def _cupo(activo: bool = True) -> CupoMarketing:
    return CupoMarketing(
        activo=activo,
        limite=100,
        consumo=0,
        consumo_dia=0,
        tope_diario=None,
        disponibles=100,
        puede_enviar=activo,
        funcionalidades={
            "fecha_especial": True,
            "te_extranamos": True,
            "cupones_visitas": True,
        },
        consumo_fuente="test",
        consumo_error="",
    )


def test_resolver_sin_marketing_activo():
    with patch(RUTA_CUPO, return_value=_cupo(activo=False)):
        resultado = resolver_cupon_disponibilidad_pos(1)

    assert resultado == {
        "habilitado": False,
        "marketing_activo": False,
        "programas_activos": False,
        "campanas_activas": False,
    }


def test_resolver_con_campana_activa_no_habilita_cupon_pos():
    ReglaCampaniaFactory(activa=True)

    with patch(RUTA_CUPO, return_value=_cupo(activo=True)):
        resultado = resolver_cupon_disponibilidad_pos(1)

    assert resultado["habilitado"] is False
    assert resultado["marketing_activo"] is True
    assert resultado["campanas_activas"] is False


def test_resolver_con_programa_visita_activo():
    ProgramaCuponVisita.objects.create(
        nombre="Fidelización test",
        visitas_requeridas=3,
        beneficio="10% descuento",
        valor_descuento=10,
        activo=True,
    )

    with patch(RUTA_CUPO, return_value=_cupo(activo=True)):
        resultado = resolver_cupon_disponibilidad_pos(1)

    assert resultado["habilitado"] is True
    assert resultado["programas_activos"] is True


def test_disponibilidad_pos_por_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    ProgramaCuponVisita.objects.create(
        nombre="Fidelización test",
        visitas_requeridas=3,
        beneficio="10% descuento",
        valor_descuento=10,
        activo=True,
    )

    with patch(
        "ewoa.marketing.views.marketing._empresa_id_y_nombre",
        return_value=(1, "Empresa test"),
    ), patch(RUTA_CUPO, return_value=_cupo(activo=True)):
        respuesta = api_client.get(reverse("api:marketing:cupones-disponibilidad-pos"))

    assert respuesta.status_code == 200
    assert respuesta.data["habilitado"] is True
    assert respuesta.data["programas_activos"] is True
