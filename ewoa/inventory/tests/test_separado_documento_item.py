"""Tests — validación de disponible al adicionar ítem en separado."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError
from ewoa.inventory.errors.errores_separado import SeparadoInventarioInsuficienteError
from ewoa.inventory.serializers.documentos import DocumentoItemSerializer
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.separado_test_utils import (
    activar_validacion_existencias,
    saldo_fisico,
    tipo_separado,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _user_item():
    user = UserFactory()
    for codename in ("add_documentoitem", "view_documentoitem", "change_documentoitem"):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="inventory",
            content_type__model="documentoitem",
        )
        user.user_permissions.add(perm)
    return user


def test_crear_item_separado_sin_disponible_falla():
    activar_validacion_existencias()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_item()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 5, 10))
    bodega = BodegaFactory(maneja_existencias=True)
    producto = ProductoFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "1")

    serializer = DocumentoItemSerializer(
        data={
            "documento": doc.id,
            "bodega": bodega.id,
            "producto": producto.id,
            "cantidad": 5,
            "precio_unitario": 1000,
        }
    )
    with pytest.raises(SeparadoInventarioInsuficienteError):
        DocumentoItemService.crear_item(user, serializer)


def test_crear_item_separado_con_disponible_ok():
    activar_validacion_existencias()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_item()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 5, 10))
    bodega = BodegaFactory(maneja_existencias=True)
    producto = ProductoFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "10")

    serializer = DocumentoItemSerializer(
        data={
            "documento": doc.id,
            "bodega": bodega.id,
            "producto": producto.id,
            "cantidad": 3,
            "precio_unitario": 1000,
        }
    )
    result = DocumentoItemService.crear_item(user, serializer)
    assert Decimal(str(result["data"]["cantidad"])) == Decimal("3")


def test_disponible_resta_compromiso_otro_separado():
    activar_validacion_existencias()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_item()
    tipo = tipo_separado()
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)

    doc1 = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 5, 10))
    saldo_fisico(doc1, bodega, producto, "5")
    DocumentoItemFactory(
        documento=doc1,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("4"),
    )
    from ewoa.inventory.services.separado_inventario_service import (
        SeparadoInventarioService,
    )

    SeparadoInventarioService.comprometer_documento_cerrado(doc1)

    doc2 = DocumentoFactory(tipo_de_documento=tipo, fecha=doc1.fecha)
    serializer = DocumentoItemSerializer(
        data={
            "documento": doc2.id,
            "bodega": bodega.id,
            "producto": producto.id,
            "cantidad": 2,
            "precio_unitario": 100,
        }
    )
    with pytest.raises(SeparadoInventarioInsuficienteError):
        DocumentoItemService.crear_item(user, serializer)


def test_update_item_separado_sin_precio_mantiene_precio_unitario():
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_item()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 5, 10))
    bodega = BodegaFactory(maneja_existencias=True)
    producto = ProductoFactory(maneja_existencias=True)
    item = DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        producto=producto,
        cantidad=Decimal("2"),
        precio_unitario=Decimal("1500"),
    )
    serializer = DocumentoItemSerializer(
        item,
        data={"cantidad": 4},
        partial=True,
    )
    result = DocumentoItemService.update_item(user, item.id, serializer)
    fila = result["data"]
    if isinstance(fila, list):
        fila = fila[0]
    assert Decimal(str(fila["precio_unitario"])) == Decimal("1500")
    assert Decimal(str(fila["cantidad"])) == Decimal("4")


def test_update_item_separado_no_permite_cambiar_precio():
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_item()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 5, 10))
    bodega = BodegaFactory(maneja_existencias=True)
    producto = ProductoFactory(maneja_existencias=True)
    item = DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        producto=producto,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("1000"),
    )
    serializer = DocumentoItemSerializer(
        item,
        data={"precio_unitario": 2000},
        partial=True,
    )
    with pytest.raises(DocumentoItemCreateError) as exc_info:
        DocumentoItemService.update_item(user, item.id, serializer)
    assert "precio" in str(exc_info.value.detail).lower()
