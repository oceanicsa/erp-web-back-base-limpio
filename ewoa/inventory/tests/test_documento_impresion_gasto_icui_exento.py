"""
PDF / tabla impuestos — gastos ICUI·IBUA y IVA exento·excluido.
"""

# pylint: disable=redefined-outer-name,protected-access

from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import ModoDetalleDocumentoChoices
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.tests.factories import (
    DianTarifaIvaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)

pytestmark = pytest.mark.django_db


def _req_impresion():
    return type("Req", (), {"user": None, "GET": {"formato": "carta"}})()


@pytest.fixture
def fc_gasto_modo():
    return DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        ),
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tot_valor_iva=Decimal("0"),
        tot_valor_inc=Decimal("0"),
        tot_valor_icui=Decimal("10000"),
        tot_valor_ibua=Decimal("2500"),
        tot_gran_total=Decimal("112500"),
    )


def test_impresion_gasto_icui_ibua_en_tabla_impuestos(fc_gasto_modo):
    cat, _ = CategoriaGasto.objects.get_or_create(
        codigo="ADM-ICUI",
        defaults={"nombre": "Admin ICUI", "activo": True},
    )
    gasto = Gasto.objects.create(
        codigo="G-ICUI-01",
        nombre="Arriendo ICUI IBUA",
        categoria=cat,
        activo=True,
    )
    GastoDocumento.objects.create(
        documento=fc_gasto_modo,
        gasto=gasto,
        valor_base=Decimal("100000"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        valor_consumo=Decimal("0"),
        porcentaje_icui=Decimal("10"),
        valor_icui=Decimal("10000"),
        valor_ibua=Decimal("2500"),
        valor_total=Decimal("112500"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        fc_gasto_modo, _req_impresion()
    )
    nombres = [i["nombre"] for i in contexto["impuestos"]]
    assert any(n == "ICUI" for n in nombres)
    assert any(n == "IBUA" for n in nombres)
    icui = next(i for i in contexto["impuestos"] if i["nombre"] == "ICUI")
    assert float(icui["total"]) == 10000.0
    assert float(icui["porcentaje"]) == 10.0


def test_impresion_iva_exento_gasto_en_tabla(fc_gasto_modo):
    tarifa_exento = DianTarifaIva.objects.filter(exento=True, porcentaje=0).first()
    if tarifa_exento is None:
        tarifa_exento = DianTarifaIvaFactory(exento=True, excluido=False, porcentaje=0)

    cat, _ = CategoriaGasto.objects.get_or_create(
        codigo="ADM-EX",
        defaults={"nombre": "Admin exento", "activo": True},
    )
    gasto = Gasto.objects.create(
        codigo="G-EX-01",
        nombre="Servicio exento",
        categoria=cat,
        activo=True,
    )
    fc_gasto_modo.tot_valor_icui = Decimal("0")
    fc_gasto_modo.tot_valor_ibua = Decimal("0")
    fc_gasto_modo.tot_gran_total = Decimal("80000")
    fc_gasto_modo.save(
        update_fields=["tot_valor_icui", "tot_valor_ibua", "tot_gran_total"]
    )

    GastoDocumento.objects.create(
        documento=fc_gasto_modo,
        gasto=gasto,
        valor_base=Decimal("80000"),
        impuesto_iva=tarifa_exento,
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        valor_total=Decimal("80000"),
    )

    contexto = DocumentoImpresionService._preparar_contexto(
        fc_gasto_modo, _req_impresion()
    )
    exento = next(
        (i for i in contexto["impuestos"] if i["nombre"] == "IVA Exento"),
        None,
    )
    assert exento is not None
    assert float(exento["total"]) == 0.0
    assert float(exento["base"]) == 80000.0
    assert float(exento["porcentaje"]) == 0.0


def test_calcular_impuestos_iva_excluido_directo():
    tarifa = DianTarifaIvaFactory(exento=False, excluido=True, porcentaje=0)
    from types import SimpleNamespace

    items = [
        SimpleNamespace(
            impuesto_iva=tarifa,
            tot_valor_iva=Decimal("0"),
            precio_unitario=Decimal("50000"),
            cantidad=Decimal("1"),
        )
    ]
    filas = DocumentoImpresionService._filas_iva_exento_excluido_desde_items(items)
    assert len(filas) == 1
    assert filas[0]["nombre"] == "IVA Excluido"
    assert filas[0]["total"] == 0.0
    assert filas[0]["base"] == 50000.0
