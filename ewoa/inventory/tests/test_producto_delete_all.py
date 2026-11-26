"""Eliminación masiva de productos y desarme previo de kits."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.inventory.models.productos import KitComponente, Producto
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.tests.factories import (
    KitComponenteFactory,
    ProductoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _user_delete_producto():
    user = UserFactory()
    perm = Permission.objects.get(codename="delete_producto")
    user.user_permissions.add(perm)
    user.save()
    return user


def _request_post(user):
    request = APIRequestFactory().post("/api/inventory/productos/delete-all/")
    request.user = user
    return request


@pytest.mark.django_db
def test_delete_all_no_cuenta_precios_como_producto_en_uso():
    from ewoa.inventory.tests.factories import ProductoPrecioFactory

    user = _user_delete_producto()
    producto = ProductoFactory(activo=True)
    ProductoPrecioFactory(producto=producto, numero_precio=1)

    result = ProductoService.delete_all(_request_post(user))

    assert result["data"]["eliminados"] == 1
    assert result["data"]["no_eliminados"] == 0
    assert not Producto.objects.filter(id=producto.id).exists()


@pytest.mark.django_db
def test_delete_all_elimina_componentes_kit_antes_de_productos():
    user = _user_delete_producto()
    componente = ProductoFactory(activo=True)
    kit = ProductoFactory(activo=True, es_kit=True)
    KitComponenteFactory(
        producto_kit=kit,
        producto_componente=componente,
        cantidad=Decimal("1"),
    )
    suelto = ProductoFactory(activo=True)

    result = ProductoService.delete_all(_request_post(user))

    assert KitComponente.objects.count() == 0
    assert not Producto.objects.filter(id=componente.id).exists()
    assert not Producto.objects.filter(id=kit.id).exists()
    assert not Producto.objects.filter(id=suelto.id).exists()
    assert result["data"]["kits_componentes_eliminados"] >= 1
    assert result["data"]["eliminados"] >= 3
