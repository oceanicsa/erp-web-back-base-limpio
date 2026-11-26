"""Resumen de métricas del mes."""

import pytest
from django.utils import timezone

from ewoa.marketing.models.base import EstadoCuponChoices, TipoDescuentoChoices
from ewoa.marketing.services.reporte_service import resumen_marketing
from ewoa.marketing.tests.factories import CuponFactory, EnvioMarketingFactory

pytestmark = pytest.mark.django_db


def test_resumen_vacio():
    datos = resumen_marketing()

    assert datos["envios_exitosos"] == 0
    assert datos["cupones_emitidos"] == 0
    assert datos["tasa_redencion"] == 0.0


def test_resumen_calcula_tasa_de_redencion(cliente):
    CuponFactory(tercero=cliente, estado=EstadoCuponChoices.EMITIDO)
    CuponFactory(tercero=cliente, estado=EstadoCuponChoices.REDIMIDO)
    CuponFactory(tercero=cliente, estado=EstadoCuponChoices.VENCIDO)
    EnvioMarketingFactory(tercero=cliente, exito=True)
    EnvioMarketingFactory(tercero=cliente, exito=False)

    datos = resumen_marketing()

    assert datos["cupones_emitidos"] == 3
    assert datos["cupones_redimidos"] == 1
    assert datos["cupones_vencidos"] == 1
    assert datos["tasa_redencion"] == 33.33
    assert datos["envios_exitosos"] == 1
    assert datos["envios_fallidos"] == 1
    assert datos["periodo_inicio"] == timezone.localdate().replace(day=1).isoformat()


def test_resumen_separa_descuentos_por_tipo(cliente):
    CuponFactory(
        tercero=cliente,
        estado=EstadoCuponChoices.REDIMIDO,
        tipo_descuento=TipoDescuentoChoices.PORCENTAJE,
        valor_descuento=15,
    )
    CuponFactory(
        tercero=cliente,
        estado=EstadoCuponChoices.REDIMIDO,
        tipo_descuento=TipoDescuentoChoices.VALOR,
        valor_descuento=20000,
    )

    datos = resumen_marketing()

    assert datos["descuento_redimido_valor_fijo"] == 20000.0
    assert datos["descuento_redimido_porcentaje_puntos"] == 15.0
    assert datos["roi_estimado_descuento"] == 20000.0
