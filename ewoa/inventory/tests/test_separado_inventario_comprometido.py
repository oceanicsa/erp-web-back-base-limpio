"""Tests: compromiso de inventario en separados."""

from decimal import Decimal

import pytest

from ewoa.inventory.constants.separado_constants import (
    MotivoLiberacionCompromisoChoices,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_separado import SeparadoInventarioInsuficienteError
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.separado import DocumentoInventarioCompromiso
from ewoa.inventory.services.separado_inventario_service import (
    SeparadoInventarioService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.separado_test_utils import (
    ESTADO_COMPROMISO_ACTIVO,
    ESTADO_COMPROMISO_CONSUMIDO,
    ESTADO_COMPROMISO_LIBERADO,
    activar_validacion_existencias,
    desactivar_validacion_existencias,
    saldo_fisico,
    tipo_separado,
)

pytestmark = pytest.mark.django_db


def test_comprometer_al_cerrar_edicion_crea_fila():
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "10")
    item = DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("3"),
    )
    activar_validacion_existencias()

    SeparadoInventarioService.comprometer_documento_cerrado(doc)

    compromiso = DocumentoInventarioCompromiso.objects.get(documento_item_id=item.id)
    assert compromiso.cantidad == Decimal("3")
    assert compromiso.estado == ESTADO_COMPROMISO_ACTIVO
    disponible = SeparadoInventarioService.cantidad_disponible_para_separado(
        anio=doc.fecha.year,
        mes=doc.fecha.month,
        bodega_id=bodega.id,
        producto_id=producto.id,
    )
    assert disponible == Decimal("7")


def test_no_permite_comprometer_mas_que_disponible():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "2")
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("5"),
    )
    activar_validacion_existencias()

    with pytest.raises(SeparadoInventarioInsuficienteError):
        SeparadoInventarioService.comprometer_documento_cerrado(doc)


def test_dos_separados_compiten_mismo_stock():
    activar_validacion_existencias()
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    tipo = tipo_separado()

    doc1 = DocumentoFactory(tipo_de_documento=tipo)
    saldo_fisico(doc1, bodega, producto, "5")
    DocumentoItemFactory(
        documento=doc1, producto=producto, bodega=bodega, cantidad=Decimal("3")
    )
    SeparadoInventarioService.comprometer_documento_cerrado(doc1)

    doc2 = DocumentoFactory(tipo_de_documento=tipo, fecha=doc1.fecha)
    DocumentoItemFactory(
        documento=doc2, producto=producto, bodega=bodega, cantidad=Decimal("3")
    )
    with pytest.raises(SeparadoInventarioInsuficienteError):
        SeparadoInventarioService.comprometer_documento_cerrado(doc2)


def test_sin_validacion_existencias_permite_comprometer_sin_saldo():
    desactivar_validacion_existencias()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("99"),
    )
    SeparadoInventarioService.comprometer_documento_cerrado(doc)
    assert DocumentoInventarioCompromiso.objects.filter(documento_id=doc.id).exists()


def test_no_compromete_si_afecta_inventario():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_SEPARADO_VENTA,
        afecta_inventario=True,
        compromete_inventario=True,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo)
    assert SeparadoInventarioService.documento_compromete_inventario(doc) is False
    DocumentoItemFactory(documento=doc, cantidad=Decimal("1"))
    SeparadoInventarioService.comprometer_documento_cerrado(doc)
    assert not DocumentoInventarioCompromiso.objects.filter(
        documento_id=doc.id
    ).exists()


def test_liberar_y_consumir_compromisos():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "10")
    item = DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("2"),
    )
    desactivar_validacion_existencias()
    SeparadoInventarioService.comprometer_documento_cerrado(doc)

    SeparadoInventarioService.liberar_compromisos_documento(
        doc, motivo=MotivoLiberacionCompromisoChoices.ANULACION
    )
    compromiso = DocumentoInventarioCompromiso.objects.get(documento_item_id=item.id)
    assert compromiso.estado == ESTADO_COMPROMISO_LIBERADO

    compromiso.estado = ESTADO_COMPROMISO_ACTIVO
    compromiso.save(update_fields=["estado"])
    SeparadoInventarioService.consumir_compromisos_al_facturar(doc)
    compromiso.refresh_from_db()
    assert compromiso.estado == ESTADO_COMPROMISO_CONSUMIDO
    assert compromiso.motivo_liberacion == MotivoLiberacionCompromisoChoices.FACTURACION


def test_excluir_documento_en_disponible():
    activar_validacion_existencias()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "10")
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("4"),
    )
    SeparadoInventarioService.comprometer_documento_cerrado(doc)

    sin_excluir = SeparadoInventarioService.cantidad_disponible_para_separado(
        anio=doc.fecha.year,
        mes=doc.fecha.month,
        bodega_id=bodega.id,
        producto_id=producto.id,
    )
    con_excluir = SeparadoInventarioService.cantidad_disponible_para_separado(
        anio=doc.fecha.year,
        mes=doc.fecha.month,
        bodega_id=bodega.id,
        producto_id=producto.id,
        excluir_documento_id=doc.id,
    )
    assert sin_excluir == Decimal("6")
    assert con_excluir == Decimal("10")
