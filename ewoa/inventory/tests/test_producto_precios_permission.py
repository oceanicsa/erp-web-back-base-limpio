"""Pruebas del permiso view_producto_precios en productos."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.inventory.services.producto_precio_helpers import (
    PERMISSION_VIEW_PRODUCTO_PRECIOS,
    ProductoPrecioHelpers,
)
from ewoa.inventory.tests.factories import ProductoFactory, ProductoPrecioFactory

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.unit
class TestProductoPreciosPermission:
    def _permiso_precios(self):
        return Permission.objects.get(codename="view_producto_precios")

    def test_usuario_sin_permiso_no_ve_precios(self):
        user = User.objects.create_user(
            username="sin_precios",
            email="sin_precios@example.com",
            password="testpass123",
        )
        producto = ProductoFactory()
        ProductoPrecioFactory(producto=producto, numero_precio=1, precio=100)

        assert ProductoPrecioHelpers.user_can_view_precios(user) is False
        assert (
            ProductoPrecioHelpers.sanitize_precios_data_for_user(
                user, [{"numero_precio": 1, "precio": 50}]
            )
            is None
        )

    def test_usuario_con_permiso_ve_precios(self):
        user = User.objects.create_user(
            username="con_precios",
            email="con_precios@example.com",
            password="testpass123",
        )
        user.user_permissions.add(self._permiso_precios())
        producto = ProductoFactory()
        ProductoPrecioFactory(producto=producto, numero_precio=1, precio=100)

        assert ProductoPrecioHelpers.user_can_view_precios(user) is True
        precios = ProductoPrecioHelpers.get_precios(producto)
        assert len(precios) == 1
        from decimal import Decimal

        assert Decimal(str(precios[0]["precio"])) == Decimal("100")

    def test_superusuario_tiene_permiso(self):
        user = User.objects.create_superuser(
            username="admin_precios",
            email="admin_precios@example.com",
            password="testpass123",
        )
        assert user.has_perm(PERMISSION_VIEW_PRODUCTO_PRECIOS) is True
        assert ProductoPrecioHelpers.user_can_view_precios(user) is True
