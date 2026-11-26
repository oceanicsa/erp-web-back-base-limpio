"""Pruebas de selección incremental para impresión de comanda POS."""

from decimal import Decimal

import pytest

from ewoa.inventory.tests.factories import DocumentoFactory, DocumentoItemFactory
from ewoa.pos.models.comanda_impresion import PosDocumentoComandaImpresion
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
    ItemComandaImpresion,
)


def _lote_completo(*items):
    return [ItemComandaImpresion(item=item, cantidad=item.cantidad) for item in items]


def _ids(lineas):
    return {linea.item.id for linea in lineas}


def _cantidades(lineas):
    return {linea.item.id: linea.cantidad for linea in lineas}


@pytest.mark.django_db
def test_primera_impresion_incluye_todos_los_items():
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1)
    i2 = DocumentoItemFactory(documento=documento, numero_item=2)

    res = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )
    lineas = res.lineas

    assert res.es_reimpresion_ultimo_lote is False
    assert _ids(lineas) == {i1.id, i2.id}
    assert _cantidades(lineas) == {i1.id: i1.cantidad, i2.id: i2.cantidad}


@pytest.mark.django_db
def test_segunda_impresion_sin_nuevos_repite_ultimo_lote():
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1)
    i2 = DocumentoItemFactory(documento=documento, numero_item=2)

    lote = _lote_completo(i1, i2)
    ComandaImpresionIncrementalService.registrar_lote_impreso(documento.id, lote)

    res = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )
    lineas = res.lineas

    assert res.es_reimpresion_ultimo_lote is True
    assert _ids(lineas) == {i1.id, i2.id}
    assert _cantidades(lineas) == {i1.id: i1.cantidad, i2.id: i2.cantidad}


@pytest.mark.django_db
def test_impresion_con_items_nuevos_solo_incluye_los_nuevos():
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1)
    i2 = DocumentoItemFactory(documento=documento, numero_item=2)

    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id, _lote_completo(i1, i2)
    )

    i3 = DocumentoItemFactory(documento=documento, numero_item=3)
    i4 = DocumentoItemFactory(
        documento=documento,
        numero_item=4,
        cantidad=Decimal("1"),
    )

    res = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )

    assert _ids(res.lineas) == {i3.id, i4.id}


@pytest.mark.django_db
def test_reimpresion_tras_lote_parcial_solo_repite_ese_lote():
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1)
    i2 = DocumentoItemFactory(documento=documento, numero_item=2)

    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id, _lote_completo(i1, i2)
    )

    i3 = DocumentoItemFactory(documento=documento, numero_item=3)
    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id, _lote_completo(i3)
    )

    res = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )

    assert _ids(res.lineas) == {i3.id}
    assert _cantidades(res.lineas) == {i3.id: i3.cantidad}


@pytest.mark.django_db
def test_incremento_cantidad_misma_linea_solo_imprime_diferencia():
    documento = DocumentoFactory()
    coca = DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        cantidad=Decimal("3"),
    )
    empanada = DocumentoItemFactory(
        documento=documento,
        numero_item=2,
        cantidad=Decimal("4"),
    )

    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id,
        [
            ItemComandaImpresion(coca, Decimal("3")),
            ItemComandaImpresion(empanada, Decimal("4")),
        ],
    )

    coca.cantidad = Decimal("4")
    coca.save(update_fields=["cantidad"])

    res = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )

    assert len(res.lineas) == 1
    assert res.lineas[0].item.id == coca.id
    assert res.lineas[0].cantidad == Decimal("1")


@pytest.mark.django_db
def test_flujo_printnode_luego_pdf_no_duplica_historico():
    """Mismo flujo POS: PrintNode registra; PDF reimprime último lote sin sumar histórico."""
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1)
    i2 = DocumentoItemFactory(documento=documento, numero_item=2)

    lote = _lote_completo(i1, i2)
    ComandaImpresionIncrementalService.registrar_lote_impreso(documento.id, lote)

    res_pdf = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )
    assert res_pdf.es_reimpresion_ultimo_lote is True
    assert _ids(res_pdf.lineas) == {i1.id, i2.id}

    estado = PosDocumentoComandaImpresion.objects.get(documento_id=documento.id)
    historico_antes = dict(estado.historico_cantidades_impresas or {})

    i3 = DocumentoItemFactory(documento=documento, numero_item=3)
    res_nuevo = ComandaImpresionIncrementalService.resolver_items_para_impresion(
        documento.id
    )
    assert _ids(res_nuevo.lineas) == {i3.id}
    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id, res_nuevo.lineas
    )

    estado.refresh_from_db()
    assert estado.historico_cantidades_impresas == {
        **historico_antes,
        str(i3.id): str(i3.cantidad),
    }


@pytest.mark.django_db
def test_agrupar_items_omitidos_incluyen_producto_desc():
    documento = DocumentoFactory()
    item = DocumentoItemFactory(documento=documento, numero_item=1)

    lineas = [
        ItemComandaImpresion(item=item, cantidad=item.cantidad),
    ]
    _buckets, _general, omitidos = (
        ComandaImpresionIncrementalService.agrupar_items_por_seccion_kds(lineas)
    )

    assert len(omitidos) == 1
    assert omitidos[0]["motivo"] == "grupo_sin_seccion_kds"
    assert omitidos[0]["producto_desc"] == item.producto.descripcion


@pytest.mark.django_db
def test_registrar_lote_persiste_cantidades_en_modelo():
    documento = DocumentoFactory()
    i1 = DocumentoItemFactory(documento=documento, numero_item=1, cantidad=Decimal("2"))

    ComandaImpresionIncrementalService.registrar_lote_impreso(
        documento.id, [ItemComandaImpresion(i1, Decimal("2"))]
    )

    estado = PosDocumentoComandaImpresion.objects.get(documento_id=documento.id)
    assert estado.ultimo_lote_cantidades == {str(i1.id): "2"}
    assert estado.historico_cantidades_impresas == {str(i1.id): "2"}
