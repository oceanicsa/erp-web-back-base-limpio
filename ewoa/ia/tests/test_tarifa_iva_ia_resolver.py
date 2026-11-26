"""Normalización de tarifa_iva en creación de producto vía IA."""

from decimal import Decimal

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.tarifa_iva_ia_resolver import normalizar_tarifa_iva_en_payload
from ewoa.inventory.tests.factories import DianTarifaIvaFactory


@pytest.mark.django_db
def test_normalizar_tarifa_iva_por_id():
    tarifa = DianTarifaIvaFactory(porcentaje=Decimal("5"), activo=True)
    raw = {"tarifa_iva": tarifa.id}
    normalizar_tarifa_iva_en_payload(raw)
    assert raw["tarifa_iva"] == tarifa.id


@pytest.mark.django_db
def test_normalizar_tarifa_iva_por_porcentaje_entero():
    tarifa = DianTarifaIvaFactory(porcentaje=Decimal("19"), activo=True)
    raw = {"tarifa_iva": 19}
    normalizar_tarifa_iva_en_payload(raw)
    assert raw["tarifa_iva"] == tarifa.id


@pytest.mark.django_db
def test_normalizar_tarifa_iva_desde_etiqueta_display():
    tarifa = DianTarifaIvaFactory(
        porcentaje=Decimal("5.00"),
        descripcion="IVA 5%",
        activo=True,
    )
    raw = {"tarifa_iva": "5.00 % (IVA 5%)"}
    normalizar_tarifa_iva_en_payload(raw)
    assert raw["tarifa_iva"] == tarifa.id


@pytest.mark.django_db
def test_normalizar_tarifa_iva_invalida():
    raw = {"tarifa_iva": "texto sin porcentaje"}
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        normalizar_tarifa_iva_en_payload(raw)
    assert "iva" in str(exc.value.motivo).lower()
