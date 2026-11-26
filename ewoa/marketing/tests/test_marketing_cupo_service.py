"""Resolución del cupo: límites del admin y consumo del tenant."""

from unittest.mock import patch

import pytest

from ewoa.marketing.services import marketing_cupo_service
from ewoa.marketing.tests.factories import EnvioMarketingFactory

pytestmark = pytest.mark.django_db

RUTA_ADMIN_DB = "ewoa.marketing.services.marketing_cupo_service._leer_desde_admin_db"
RUTA_ADMIN_API = (
    "ewoa.marketing.services.marketing_cupo_service.get_empresa_marketing_cupo"
)


def _payload(**overrides):
    data = {
        "marketing_activo": True,
        "marketing_limite_envios_mensual": 100,
        "tope_diario_correos": 10,
        "consumo_periodo": None,
        "consumo_dia": None,
        "funcionalidades": {
            "fecha_especial": True,
            "te_extranamos": True,
            "cupones_visitas": False,
        },
    }
    data.update(overrides)
    return data


def test_cupo_usa_el_consumo_del_tenant_cuando_el_admin_no_lo_trae(cliente):
    EnvioMarketingFactory.create_batch(3, tercero=cliente, exito=True)
    EnvioMarketingFactory(tercero=cliente, exito=False)

    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API, return_value=_payload()
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    assert cupo.consumo == 3
    assert cupo.disponibles == 97
    assert cupo.puede_enviar is True
    assert cupo.funcionalidad_activa("fecha_especial") is True
    assert cupo.funcionalidad_activa("cupones_visitas") is False


def test_cupo_bloquea_al_alcanzar_el_limite_mensual(cliente):
    EnvioMarketingFactory.create_batch(2, tercero=cliente, exito=True)

    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API,
        return_value=_payload(
            marketing_limite_envios_mensual=2, tope_diario_correos=None
        ),
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    assert cupo.disponibles == 0
    assert cupo.puede_enviar is False


def test_cupo_permite_excedente_cuando_el_plan_lo_habilita(cliente):
    EnvioMarketingFactory.create_batch(2, tercero=cliente, exito=True)

    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API,
        return_value=_payload(
            marketing_limite_envios_mensual=2,
            tope_diario_correos=None,
            permitir_excedente=True,
            precio_excedente_por_mil=15000,
        ),
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    assert cupo.disponibles == 0
    assert cupo.permitir_excedente is True
    assert cupo.precio_excedente_por_mil == 15000.0
    assert cupo.puede_enviar is True


def test_cupo_bloquea_al_alcanzar_el_tope_diario(cliente):
    EnvioMarketingFactory.create_batch(2, tercero=cliente, exito=True)

    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API,
        return_value=_payload(
            marketing_limite_envios_mensual=100, tope_diario_correos=2
        ),
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    assert cupo.puede_enviar is False


def test_limite_cero_se_trata_como_sin_limite(cliente):
    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API,
        return_value=_payload(
            marketing_limite_envios_mensual=0, tope_diario_correos=None
        ),
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    # 0 en el payload se normaliza a None y cae al default del sistema (1000).
    assert cupo.limite == 1000
    assert cupo.disponibles == 1000
    assert cupo.puede_enviar is True


def test_sin_admin_no_se_permite_enviar():
    with patch(RUTA_ADMIN_DB, return_value=None), patch(
        RUTA_ADMIN_API, return_value=None
    ):
        cupo = marketing_cupo_service.obtener_cupo_marketing(1)

    assert cupo.activo is False
    assert cupo.puede_enviar is False
    assert cupo.consumo_fuente == "admin_no_disponible"
