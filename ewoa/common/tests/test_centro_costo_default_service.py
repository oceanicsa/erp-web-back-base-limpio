"""
Pruebas — centro de costo 01 por defecto.
"""

from __future__ import annotations

import pytest

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.services.centro_costo_default_service import (
    CENTRO_COSTO_DEFAULT_DESCRIPCION,
    asegurar_centro_costo_default_bodega,
)
from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
class TestCentroCostoDefaultService:
    def test_crea_centro_y_asocia_bodega_principal(self):
        bodega = BodegaFactory(
            descripcion="Principal",
            prefijo="01",
            activo=True,
            centro_costo=None,
        )

        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["centro_costo_creado"] is True
        assert resultado["bodega_id"] == bodega.id
        assert resultado["bodega_asociada"] is True
        bodega.refresh_from_db()
        assert bodega.centro_costo_id == resultado["centro_costo_id"]
        centro = CentroDeCosto.objects.get(pk=resultado["centro_costo_id"])
        assert centro.descripcion == CENTRO_COSTO_DEFAULT_DESCRIPCION

    def test_idempotente_no_duplica(self):
        BodegaFactory(
            descripcion="Principal",
            prefijo="01",
            activo=True,
            centro_costo=None,
        )
        primero = asegurar_centro_costo_default_bodega()
        segundo = asegurar_centro_costo_default_bodega()

        assert (
            CentroDeCosto.objects.filter(
                descripcion=CENTRO_COSTO_DEFAULT_DESCRIPCION,
            ).count()
            == 1
        )
        assert segundo["centro_costo_creado"] is False
        assert segundo["bodega_asociada"] is False
        assert primero["centro_costo_id"] == segundo["centro_costo_id"]

    def test_usa_centro_01_existente(self):
        centro = CentroDeCostoFactory(
            descripcion=CENTRO_COSTO_DEFAULT_DESCRIPCION,
            activo=True,
        )
        bodega = BodegaFactory(prefijo="01", activo=True, centro_costo=None)

        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["centro_costo_id"] == centro.id
        assert resultado["centro_costo_creado"] is False
        bodega.refresh_from_db()
        assert bodega.centro_costo_id == centro.id

    def test_sin_bodega_activa_crea_bodega_principal_y_centro(self):
        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["omitido"] is False
        assert resultado["bodega_creada"] is True
        assert resultado["bodega_asociada"] is True
        assert CentroDeCosto.objects.filter(
            descripcion=CENTRO_COSTO_DEFAULT_DESCRIPCION,
        ).exists()

    def test_asocia_primera_bodega_activa_si_no_hay_principal(self):
        otra = BodegaFactory(
            descripcion="Secundaria",
            prefijo="02",
            activo=True,
            centro_costo=None,
        )

        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["bodega_id"] == otra.id
        assert resultado["bodega_asociada"] is True
        otra.refresh_from_db()
        assert otra.centro_costo_id == resultado["centro_costo_id"]

    def test_prefiere_bodega_activa_sobre_inactiva_principal(self):
        inactiva_principal = BodegaFactory(
            descripcion="Principal",
            prefijo="01",
            activo=False,
            centro_costo=None,
        )
        activa = BodegaFactory(
            descripcion="Sucursal",
            prefijo="03",
            activo=True,
            centro_costo=None,
        )

        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["bodega_id"] == activa.id
        inactiva_principal.refresh_from_db()
        assert inactiva_principal.activo is False

    def test_reactiva_bodega_inactiva_si_no_hay_activas(self):
        inactiva = BodegaFactory(
            descripcion="Depósito",
            prefijo="05",
            activo=False,
            centro_costo=None,
        )

        resultado = asegurar_centro_costo_default_bodega()

        assert resultado["bodega_id"] == inactiva.id
        assert resultado["bodega_reactivada"] is True
        inactiva.refresh_from_db()
        assert inactiva.activo is True
        assert inactiva.centro_costo_id == resultado["centro_costo_id"]

    def test_reasigna_centro_01_si_bodega_tenia_otro(self):
        otro_centro = CentroDeCostoFactory(descripcion="99", activo=True)
        bodega = BodegaFactory(
            descripcion="Principal",
            prefijo="01",
            activo=True,
            centro_costo=otro_centro,
        )

        resultado = asegurar_centro_costo_default_bodega()

        bodega.refresh_from_db()
        assert resultado["bodega_asociada"] is True
        assert bodega.centro_costo_id == resultado["centro_costo_id"]
        assert bodega.centro_costo_id != otro_centro.id
        assert (
            CentroDeCosto.objects.get(pk=bodega.centro_costo_id).descripcion
            == CENTRO_COSTO_DEFAULT_DESCRIPCION
        )
