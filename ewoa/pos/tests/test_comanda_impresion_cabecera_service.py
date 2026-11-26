"""
Cabecera mesa / sección restaurante en comanda POS.
"""

from __future__ import annotations

import pytest

from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.pos.services.comanda_impresion_cabecera_service import (
    ComandaImpresionCabeceraService,
)
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory


@pytest.mark.django_db
def test_seccion_restaurante_solo_si_hay_mas_de_una_en_bodega():
    seccion_a = PosSeccionBodegaFactory(descripcion="Salon")
    bodega = seccion_a.bodega
    mesa = PosSeccionMesaFactory(seccion_bodega=seccion_a, descripcion="12")
    documento = DocumentoFactory(mesa=mesa)

    cabecera = ComandaImpresionCabeceraService.resolver(documento)
    assert cabecera.mesa == "12"
    assert cabecera.seccion_restaurante is None

    PosSeccionBodegaFactory(bodega=bodega, descripcion="Terraza")
    cabecera = ComandaImpresionCabeceraService.resolver(documento)
    assert cabecera.seccion_restaurante == "Salon"


@pytest.mark.django_db
def test_sin_mesa_no_muestra_seccion_restaurante():
    documento = DocumentoFactory(mesa=None)
    cabecera = ComandaImpresionCabeceraService.resolver(documento)
    assert cabecera.mesa == "Mostrador"
    assert cabecera.seccion_restaurante is None
