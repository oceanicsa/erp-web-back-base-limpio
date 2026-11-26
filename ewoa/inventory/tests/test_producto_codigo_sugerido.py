"""Pruebas para código consecutivo sugerido de productos."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.inventory.models.productos import Producto
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.tests.factories import ProductoFactory

User = get_user_model()


def _usuario_con_permiso_crear():
    user = User.objects.create_user(
        username="test_codigo_sugerido",
        email="codigo_sugerido@test.com",
        password="testpass123",
    )
    permissions = Permission.objects.filter(
        codename__in=["add_producto", "view_producto"],
        content_type__app_label="inventory",
    )
    user.user_permissions.set(permissions)
    return user


@pytest.mark.django_db
class TestProductoCodigoSugerido:
    def test_obtener_siguiente_codigo_sin_productos(self):
        assert ProductoService.obtener_siguiente_codigo_sugerido() == "1"

    def test_obtener_siguiente_codigo_serie_1_a_5(self):
        for n in range(1, 6):
            ProductoFactory(codigo=str(n))
        assert ProductoService.obtener_siguiente_codigo_sugerido() == "6"

    def test_obtener_siguiente_codigo_ignora_codigo_manual_grande(self):
        for n in range(1, 6):
            ProductoFactory(codigo=str(n))
        ProductoFactory(codigo="99990235125")
        assert ProductoService.obtener_siguiente_codigo_sugerido() == "6"

    def test_obtener_siguiente_codigo_rellena_hueco(self):
        ProductoFactory(codigo="1")
        ProductoFactory(codigo="3")
        ProductoFactory(codigo="5")
        assert ProductoService.obtener_siguiente_codigo_sugerido() == "2"

    def test_obtener_siguiente_codigo_solo_codigo_grande_sugiere_1(self):
        ProductoFactory(codigo="99990235125")
        assert ProductoService.obtener_siguiente_codigo_sugerido() == "1"

    def test_resolver_codigo_incrementa_si_ocupado(self):
        ProductoFactory(codigo="50")
        assert ProductoService._resolver_codigo_disponible("50") == "51"

    def test_create_con_codigo_ocupado_lanza_error(self):
        from ewoa.inventory.errors.errores_producto import ProductoAlreadyExistsError

        user = _usuario_con_permiso_crear()
        existente = ProductoFactory(codigo="200")
        data = {
            "codigo": "200",
            "descripcion": "Producto prueba codigo consecutivo",
            "activo": True,
            "maneja_existencias": True,
            "usar_en_facturacion": True,
            "unidad_medida": existente.unidad_medida_id,
            "grupo": existente.grupo_id,
            "subgrupo": existente.subgrupo_id,
            "tarifa_iva": existente.tarifa_iva_id,
            "tipo_inventario": existente.tipo_inventario_id,
        }
        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        with pytest.raises(ProductoAlreadyExistsError):
            ProductoService.create_producto(user, serializer)
