"""Importación productos: IVA 0 %, desambiguación y régimen."""

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import RegimenFactory
from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.core.tests.factories import SuscriptorEmpresaFactory, UnidadDeMedidaFactory
from ewoa.importer.fk_resolve import resolve_tarifa_iva_importacion
from ewoa.importer.validacion_importacion import (
    mensaje_tarifa_iva_regimen_importacion,
    validar_valor_campo_importacion,
)
from ewoa.inventory.tests.factories import DianTarifaIvaFactory

pytestmark = pytest.mark.django_db


def _campo_tarifa_iva():
    return CampoDescripcionTipoImportar(
        llave="tarifa_iva_descripcion",
        titulo="Tarifa de iva",
        tipo=str,
    )


def test_resolve_iva_0_plain_por_descripcion():
    tarifa = DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    DianTarifaIvaFactory(
        descripcion="Exento",
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )
    resolved = resolve_tarifa_iva_importacion("IVA 0%")
    assert resolved.id == tarifa.id


def test_resolve_iva_0_celda_0_elige_tarifa_plana_si_existe():
    plain = DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    DianTarifaIvaFactory(
        descripcion="Exento",
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )
    resolved = resolve_tarifa_iva_importacion("0")
    assert resolved.id == plain.id


def test_resolve_iva_0_generico_ambiguo_sin_tarifa_plana():
    DianTarifaIvaFactory(
        descripcion="Exento",
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )
    DianTarifaIvaFactory(
        descripcion="Excluido",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=True,
    )
    with pytest.raises(ValueError, match="varias tarifas"):
        resolve_tarifa_iva_importacion("0")


def test_resolve_iva_0_exento_por_texto():
    DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    exento = DianTarifaIvaFactory(
        descripcion="Exento",
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
    )
    resolved = resolve_tarifa_iva_importacion("Exento")
    assert resolved.id == exento.id


def test_validacion_fila_iva_0_regimen_no_responsable_ok():
    UnidadDeMedidaFactory()
    tarifa = DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    SuscriptorEmpresaFactory(
        regimen=RegimenFactory(descripcion="No responsable de IVA")
    )
    err = validar_valor_campo_importacion(_campo_tarifa_iva(), "IVA 0%")
    assert err is None
    assert mensaje_tarifa_iva_regimen_importacion(tarifa) is None


def test_validacion_fila_iva_0_regimen_responsable_rechaza():
    DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    SuscriptorEmpresaFactory(regimen=RegimenFactory(descripcion="Responsable de IVA"))
    err = validar_valor_campo_importacion(_campo_tarifa_iva(), "IVA 0%")
    assert err is not None
    assert "no es responsable" in err.lower() or "0 %" in err
