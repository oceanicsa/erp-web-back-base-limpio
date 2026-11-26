"""
Producción: costo entrada desde consumos (promedio) + costo_adicional kit.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoItem, OrigenChoices, SaldoProducto
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    KitComponenteFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.fixture(scope="session")
def _instalar_trigger_saldos_en_tests(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        call_command("instalar_trigger_saldos", verbosity=0)


@pytest.fixture(autouse=True)
def _triggers(_instalar_trigger_saldos_en_tests):
    pass


def _tipo_produccion(tipo_conk):
    return TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
        toma_costo_promedio=False,
        afecta_inventario=True,
        requiere_cantidad=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        activo=True,
    )


@pytest.mark.django_db
def test_produccion_asigna_costo_desde_consumo_y_actualiza_kit():
    """MP saldo 10×100 + entrada 10×200 → promedio 150.

    Kit 1×MP; producción 2 uds → consumo 2×150=300 + adicional 50/ud.
    """
    user = UserFactory(bodega=BodegaFactory(maneja_existencias=True, activo=True))
    periodo = PeriodoFactory(anio=2026, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = user.bodega

    tipo_conk = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        toma_costo_promedio=True,
        afecta_inventario=True,
        requiere_cantidad=True,
        activo=True,
    )
    tipo_prod = _tipo_produccion(tipo_conk)

    mp = ProductoFactory(
        es_kit=False,
        maneja_existencias=True,
        costo_ultimo=Decimal("100"),
    )
    semielaborado = ProductoFactory(
        es_kit=True,
        maneja_existencias=True,
        costo_ultimo=Decimal("0"),
        costo_adicional=Decimal("50"),
    )
    KitComponenteFactory(
        producto_kit=semielaborado,
        producto_componente=mp,
        cantidad=Decimal("1"),
    )

    doc_ini = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        ),
        fecha=date(periodo.anio, periodo.mes, 5),
        usuario=user,
        forma_de_pago=None,
    )
    DocumentoItemFactory(
        documento=doc_ini,
        bodega=bodega,
        producto=mp,
        cantidad=Decimal("10"),
        costo_unitario=Decimal("100"),
        costo_total=Decimal("1000"),
    )

    doc_seg = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        ),
        fecha=date(periodo.anio, periodo.mes, 8),
        usuario=user,
        forma_de_pago=None,
    )
    DocumentoItemFactory(
        documento=doc_seg,
        bodega=bodega,
        producto=mp,
        cantidad=Decimal("10"),
        costo_unitario=Decimal("200"),
        costo_total=Decimal("2000"),
    )

    saldo_mp = SaldoProducto.objects.get(
        anio=periodo.anio, mes=periodo.mes, bodega=bodega, producto=mp
    )
    assert saldo_mp.saldo_total == Decimal("20")
    assert saldo_mp.costo_total == Decimal("3000")

    doc_prod = DocumentoFactory(
        tipo_de_documento=tipo_prod,
        fecha=date(periodo.anio, periodo.mes, 12),
        usuario=user,
        forma_de_pago=None,
    )
    item_prod = DocumentoItemFactory(
        documento=doc_prod,
        bodega=bodega,
        producto=semielaborado,
        cantidad=Decimal("2"),
        costo_unitario=Decimal("0"),
        costo_total=Decimal("0"),
        precio_unitario=Decimal("0"),
    )
    DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item_prod, user)

    item_prod.refresh_from_db()
    semielaborado.refresh_from_db()

    # 2 uds × 1 MP × 150 promedio + 50 adicional × 2 = 400 total → 200/ud
    assert item_prod.costo_unitario == Decimal("200.000000")
    assert item_prod.costo_total == Decimal("400.000000")
    assert semielaborado.costo_ultimo == Decimal("200.0000")

    conk = doc_prod.documento_consumo_kit
    consumo_mp = DocumentoItem.objects.get(
        documento=conk,
        origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        producto=mp,
    )
    assert consumo_mp.costo_unitario == Decimal("150.000000")
    assert consumo_mp.costo_total == Decimal("300.000000")
