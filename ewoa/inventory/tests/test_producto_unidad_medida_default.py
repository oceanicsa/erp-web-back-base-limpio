"""
Unidad de medida por defecto «Unidad» al crear productos sin unidad.
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.tests.factories import UnidadDeMedidaFactory
from ewoa.importer.models.inventory import ImportarInventoryProducto
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.tests.factories import DianTarifaIvaFactory

User = get_user_model()

pytestmark = pytest.mark.django_db


def _usuario_crear():
    user = User.objects.create_user(
        username="test_um_default",
        email="um_default@test.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=["add_producto", "view_producto"],
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _unidad_por_defecto() -> UnidadDeMedida:
    return UnidadDeMedida.objects.filter(descripcion__iexact="Unidad").first() or (
        UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    )


@pytest.mark.unit
def test_create_producto_sin_unidad_asigna_unidad_por_defecto():
    user = _usuario_crear()
    unidad_default = _unidad_por_defecto()
    otra = UnidadDeMedidaFactory(codigo="KGX", descripcion="kilogramo-x")
    iva = DianTarifaIvaFactory()

    data = {
        "codigo": "P-UM-1",
        "descripcion": "Producto sin unidad explícita",
        "activo": True,
        "maneja_existencias": True,
        "usar_en_facturacion": True,
        "tarifa_iva": iva.id,
        "unidad_medida": None,
    }
    serializer = ProductoSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    result = ProductoService.create_producto(user, serializer)
    producto = Producto.objects.get(pk=result["data"]["id"])
    assert producto.unidad_medida_id == unidad_default.id
    assert producto.unidad_medida_id != otra.id


@pytest.mark.unit
def test_create_producto_con_unidad_respetada():
    user = _usuario_crear()
    _unidad_por_defecto()
    codigo_kg = f"KG{uuid.uuid4().hex[:6].upper()}"
    kilo = UnidadDeMedidaFactory(codigo=codigo_kg, descripcion="kilogramo-2")
    iva = DianTarifaIvaFactory()

    data = {
        "codigo": "P-UM-2",
        "descripcion": "Producto con kilogramo",
        "activo": True,
        "maneja_existencias": True,
        "usar_en_facturacion": True,
        "tarifa_iva": iva.id,
        "unidad_medida": kilo.id,
    }
    serializer = ProductoSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    result = ProductoService.create_producto(user, serializer)
    producto = Producto.objects.get(pk=result["data"]["id"])
    assert producto.unidad_medida_id == kilo.id


@pytest.mark.unit
def test_importar_producto_sin_unidad_usa_unidad():
    unidad_default = _unidad_por_defecto()
    staging = ImportarInventoryProducto(
        descripcion="Importado sin UM",
        unidad_medida_descripcion="",
        maneja_existencias=True,
    )
    campos = staging.obtener_campos_con_valor()
    assert campos["unidad_medida"].id == unidad_default.id


@pytest.mark.unit
def test_importar_producto_con_unidad_respetada():
    _unidad_por_defecto()
    kilo = UnidadDeMedidaFactory(codigo="KG3", descripcion="kilogramo-3")
    staging = ImportarInventoryProducto(
        descripcion="Importado con KG",
        unidad_medida_descripcion="kilogramo-3",
        maneja_existencias=True,
    )
    campos = staging.obtener_campos_con_valor()
    assert campos["unidad_medida"].id == kilo.id
