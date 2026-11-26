"""Cotización (afecta_inventario=False) no debe bajar saldo en listado/POS."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.services.producto_saldo_listado_service import (
    ProductoSaldoListadoService,
)
from ewoa.inventory.services.saldos_detallado_service import SaldosDetalladoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.test_saldo_producto_procedure import _configurar_flags_saldos


def test_aplicar_movimiento_ignora_cotizacion():
    tipo = SimpleNamespace(
        afecta_inventario=False,
        es_traslado=lambda: False,
        es_entrada=lambda: False,
        es_salida=lambda: True,
        toma_costo_promedio=True,
    )
    item = SimpleNamespace(
        documento=SimpleNamespace(tipo_de_documento=tipo),
        cantidad=Decimal("5"),
        costo_total=Decimal("50"),
        costo_unitario=Decimal("10"),
        bodega_id=1,
        bodega_destino_id=None,
        traslado_costo_total=Decimal("0"),
    )
    saldo, valor = SaldosDetalladoService._aplicar_movimiento(
        item, 1, Decimal("100"), Decimal("1000")
    )
    assert saldo == Decimal("100")
    assert valor == Decimal("1000")


@pytest.mark.django_db
def test_cotizacion_no_reduce_saldo_calcular_saldo_listado():
    call_command("instalar_trigger_saldos", verbosity=0)
    _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

    bodega = BodegaFactory(maneja_existencias=True, activo=True)
    producto = ProductoFactory(maneja_existencias=True, activo=True, costo_ultimo=10)
    tipo_entrada = TipoDocumentoFactory(
        naturaleza=NaturalezaChoices.ENTRADA,
        afecta_inventario=True,
        requiere_cantidad=True,
    )
    tipo_cot = TipoDocumentoFactory(
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_COTIZACION_VENTA,
        afecta_inventario=False,
        requiere_cantidad=True,
        toma_costo_promedio=True,
    )
    hoy = date.today()
    doc_ent = DocumentoFactory(tipo_de_documento=tipo_entrada, fecha=hoy)
    DocumentoItem.objects.create(
        documento=doc_ent,
        numero_item=1,
        bodega=bodega,
        bodega_destino=bodega,
        producto=producto,
        cantidad=Decimal("20"),
        costo_unitario=Decimal("10"),
        costo_total=Decimal("200"),
        precio_unitario=Decimal("0"),
        precio_total=Decimal("0"),
    )
    saldo_tabla = SaldoProducto.objects.get(
        anio=hoy.year,
        mes=hoy.month,
        bodega=bodega,
        producto=producto,
    )
    assert saldo_tabla.saldo_total == Decimal("20")

    doc_cot = DocumentoFactory(tipo_de_documento=tipo_cot, fecha=hoy)
    DocumentoItem.objects.create(
        documento=doc_cot,
        numero_item=1,
        bodega=bodega,
        bodega_destino=bodega,
        producto=producto,
        cantidad=Decimal("8"),
        costo_unitario=Decimal("10"),
        costo_total=Decimal("80"),
        precio_unitario=Decimal("15"),
        precio_total=Decimal("120"),
    )
    saldo_tabla.refresh_from_db()
    assert saldo_tabla.saldo_total == Decimal("20")

    saldo_listado = ProductoSaldoListadoService._calcular_saldo(
        producto.id, bodega.id
    )
    assert saldo_listado == 20.0
