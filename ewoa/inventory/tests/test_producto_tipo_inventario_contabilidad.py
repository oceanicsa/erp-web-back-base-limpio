"""tipo_inventario es obligatorio solo si la empresa tiene módulo de contabilidad."""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_producto import ProductoRequiredFieldError
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.tests.factories import (
    DianTarifaIvaFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaFactory,
)

User = get_user_model()

PATCH_MODULO = (
    "ewoa.inventory.services.producto_services."
    "empresa_tiene_modulo_contabilidad_para_usuario"
)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestProductoTipoInventarioSegunContabilidad:
    def _user_con_permisos(self):
        user = User.objects.create_user(
            username="prod_tipo_ctb",
            email="prod_tipo_ctb@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["add_producto", "change_producto", "view_producto"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _data(self, **kwargs):
        defaults = {
            "codigo": "PROD-TI-001",
            "descripcion": "Producto tipo inventario",
            "unidad_medida": UnidadDeMedidaFactory().id,
            "tarifa_iva": DianTarifaIvaFactory().id,
            "activo": True,
            "maneja_existencias": True,
            "usar_en_facturacion": True,
            "tipo_inventario": None,
        }
        defaults.update(kwargs)
        return defaults

    @patch(PATCH_MODULO, return_value=False)
    def test_create_sin_contabilidad_sin_tipo_guarda_null(self, _mock):
        user = self._user_con_permisos()
        serializer = ProductoSerializer(data=self._data())
        assert serializer.is_valid(), serializer.errors
        resultado = ProductoService.create_producto(user=user, serializer=serializer)
        producto = Producto.objects.get(id=resultado["data"]["id"])
        assert producto.tipo_inventario_id is None

    @patch(PATCH_MODULO, return_value=True)
    def test_create_con_contabilidad_sin_tipo_falla(self, _mock):
        user = self._user_con_permisos()
        serializer = ProductoSerializer(data=self._data())
        assert serializer.is_valid(), serializer.errors
        with pytest.raises(ProductoRequiredFieldError) as exc:
            ProductoService.create_producto(user=user, serializer=serializer)
        assert exc.value.error_code == "PRO_004"
        assert "Tipo de contabilización" in str(exc.value.detail)

    @patch(PATCH_MODULO, return_value=True)
    def test_create_con_contabilidad_con_tipo_ok(self, _mock):
        user = self._user_con_permisos()
        tipo = TipoDeInventarioFactory()
        serializer = ProductoSerializer(data=self._data(tipo_inventario=tipo.id))
        assert serializer.is_valid(), serializer.errors
        resultado = ProductoService.create_producto(user=user, serializer=serializer)
        producto = Producto.objects.get(id=resultado["data"]["id"])
        assert producto.tipo_inventario_id == tipo.id
