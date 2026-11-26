"""
Pruebas unitarias para ProductoService - C?digos de Barras
Basado en el documento funcional de Productos, secci?n 2.9 C?digos de Barra
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.inventory.errors.errores_producto import ProductoValidationError
from ewoa.inventory.models.productos import Producto, ProductoCodigoBarra
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.tests.factories import (
    DianIbuaTarifaFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    GrupoFactory,
    ProductoCodigoBarraFactory,
    ProductoFactory,
    SubgrupoFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaFactory,
)

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestProductoServiceCodigosBarraAdicionar:
    """Pruebas unitarias para ProductoService.create_producto con c?digos de barras"""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos para crear productos"""
        user = User.objects.create_user(
            username="testuser_producto",
            email="test_producto@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["add_producto", "view_producto"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos para crear productos"""
        return User.objects.create_user(
            username="testuser_no_perm_producto",
            email="test_no_perm_producto@example.com",
            password="testpass123",
        )

    def _create_producto_data(self, **kwargs):
        """Crear datos b?sicos para un producto"""
        defaults = {
            "codigo": "PROD001",
            "descripcion": "Producto de Prueba",
            "unidad_medida": UnidadDeMedidaFactory().id,
            "grupo": GrupoFactory().id,
            "subgrupo": SubgrupoFactory().id,
            "tipo_inventario": TipoDeInventarioFactory().id,
            "tarifa_iva": DianTarifaIvaFactory().id,
            "tarifa_inc": DianTarifaIncFactory().id,
            "tarifa_ibua": DianIbuaTarifaFactory().id,
            "activo": True,
            "maneja_existencias": True,
            "usar_en_facturacion": True,
        }
        defaults.update(kwargs)
        return defaults

    def test_cuando_indica_un_codigo_de_barras_entonces_lo_registra(self):
        """Cuando se indica un codigo de barras, entonces lo registra."""
        user = self._create_user_with_permissions()
        data = self._create_producto_data()
        codigos_barra = ["1234567890123"]

        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = ProductoService.create_producto(
            user=user,
            serializer=serializer,
            codigos_barra_data=codigos_barra,
        )

        assert resultado["message"] == "Producto creado exitosamente"
        producto = Producto.objects.get(id=resultado["data"]["id"])
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 1
        assert codigos_barra_db.first().codigo_barra == "1234567890123"

    def test_create_sin_tipo_inventario_ok(self):
        """tipo_inventario es opcional sin módulo de contabilidad; con módulo es obligatorio."""
        user = self._create_user_with_permissions()
        data = self._create_producto_data(tipo_inventario=None)
        serializer = ProductoSerializer(data=data)
        assert serializer.is_valid(), serializer.errors
        resultado = ProductoService.create_producto(user=user, serializer=serializer)
        producto = Producto.objects.get(id=resultado["data"]["id"])
        assert producto.tipo_inventario_id is None

    def test_cuando_indica_varios_codigos_de_barras_no_repetidos_entonces_los_registra(
        self,
    ):
        """Cuando se indican varios codigo de barras no repetidos, entonces los registra."""
        user = self._create_user_with_permissions()
        data = self._create_producto_data()
        codigos_barra = ["1234567890123", "1234567890124", "1234567890125"]

        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = ProductoService.create_producto(
            user=user,
            serializer=serializer,
            codigos_barra_data=codigos_barra,
        )

        assert resultado["message"] == "Producto creado exitosamente"
        producto = Producto.objects.get(id=resultado["data"]["id"])
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 3
        codigos_barra_values = list(
            codigos_barra_db.values_list("codigo_barra", flat=True)
        )
        assert "1234567890123" in codigos_barra_values
        assert "1234567890124" in codigos_barra_values
        assert "1234567890125" in codigos_barra_values

    def test_cuando_indica_un_codigo_de_barras_vacio_entonces_genera_error_cba_004(
        self,
    ):
        """Cuando se indica un codigo de barras vac?o, entonces genera error CBA_004 - C?digo de barras requerido."""
        user = self._create_user_with_permissions()
        data = self._create_producto_data()
        codigos_barra = [""]  # C?digo vac?o

        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(ProductoValidationError) as exc_info:
            ProductoService.create_producto(
                user=user,
                serializer=serializer,
                codigos_barra_data=codigos_barra,
            )

        error_message = str(
            exc_info.value.detail.get("errors", [{}])[0].get("message", "")
        )
        assert "no puede estar vacío" in error_message.lower()

    def test_cuando_indica_varias_veces_el_mismo_codigo_de_barras_entonces_genera_error_cba_002(
        self,
    ):
        """Cuando se indican varias veces el mismo codigo de barras, entonces genera error CBA_002 - C?digo de barras existente."""
        user = self._create_user_with_permissions()
        data = self._create_producto_data()
        codigos_barra = [
            "1234567890123",
            "1234567890123",
        ]  # Mismo c?digo duplicado

        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(ProductoValidationError) as exc_info:
            ProductoService.create_producto(
                user=user,
                serializer=serializer,
                codigos_barra_data=codigos_barra,
            )

        error_message = str(
            exc_info.value.detail.get("errors", [{}])[0].get("message", "")
        )
        assert "duplicado" in error_message.lower()

    def test_cuando_indica_un_codigo_de_barras_registrado_a_otro_producto_entonces_genera_error_cba_002(
        self,
    ):
        """Cuando se indica un codigo de barras registrado a otro producto, entonces genera error CBA_002 - C?digo de barras existente."""
        user = self._create_user_with_permissions()

        # Crear un producto existente con un c?digo de barras
        producto_existente = ProductoFactory()
        ProductoCodigoBarraFactory(
            producto=producto_existente, codigo_barra="1234567890123"
        )

        # Intentar crear otro producto con el mismo c?digo de barras
        data = self._create_producto_data(codigo="PROD002")
        codigos_barra = ["1234567890123"]  # Mismo c?digo que el producto existente

        serializer = ProductoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(ProductoValidationError) as exc_info:
            ProductoService.create_producto(
                user=user,
                serializer=serializer,
                codigos_barra_data=codigos_barra,
            )

        error_message = str(
            exc_info.value.detail.get("errors", [{}])[0].get("message", "")
        )
        assert "ya existe" in error_message.lower()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestProductoServiceCodigosBarraModificar:
    """Pruebas unitarias para ProductoService.update_producto con c?digos de barras"""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos para modificar productos"""
        user = User.objects.create_user(
            username="testuser_producto_update",
            email="test_producto_update@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["change_producto", "view_producto"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_producto_data(self, producto, **kwargs):
        """Crear datos para actualizar un producto"""
        defaults = {
            "codigo": producto.codigo,
            "descripcion": producto.descripcion,
            "unidad_medida": producto.unidad_medida_id,
            "grupo": producto.grupo_id,
            "subgrupo": producto.subgrupo_id,
            "tipo_inventario": producto.tipo_inventario_id,
            "tarifa_iva": producto.tarifa_iva_id,
            "tarifa_inc": producto.tarifa_inc_id,
            "tarifa_ibua": producto.tarifa_ibua_id,
            "activo": producto.activo,
            "maneja_existencias": producto.maneja_existencias,
            "usar_en_facturacion": producto.usar_en_facturacion,
        }
        defaults.update(kwargs)
        return defaults

    def test_update_tipo_inventario_string_vacio_se_trata_como_null(self):
        """'' en tipo_inventario no debe lanzar PRO_008 (id esperado número)."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()
        data = self._create_producto_data(producto, tipo_inventario="")
        serializer = ProductoSerializer(producto, data=data)
        assert serializer.is_valid(), serializer.errors
        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
        )
        actualizado = Producto.objects.get(id=resultado["data"]["id"])
        assert actualizado.tipo_inventario_id is None

    def test_cuando_modifica_producto_sin_codigo_de_barras_y_no_se_registra_entonces_no_queda_asociado_ningun_codigo_de_barras(
        self,
    ):
        """Cuando se modifica un producto sin codigo de barras y no se registra, entonces no queda asociado ning?n c?digo de barras."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()  # Producto sin c?digos de barras

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_adicionados=None,
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 0

    def test_cuando_a_producto_sin_codigos_de_barras_se_le_registran_codigos_de_barras_entonces_queda_con_la_cantidad_asociados(
        self,
    ):
        """Cuando a un producto existente sin c?digos de barras se le registran c?digos de barras, entonces el producto queda con la cantidad de c?digos de barra asociados."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()  # Producto sin c?digos de barras

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        codigos_barra_adicionados = ["1234567890123", "1234567890124"]

        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_adicionados=codigos_barra_adicionados,
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 2
        codigos_barra_values = list(
            codigos_barra_db.values_list("codigo_barra", flat=True)
        )
        assert "1234567890123" in codigos_barra_values
        assert "1234567890124" in codigos_barra_values

    def test_cuando_a_producto_sin_codigos_de_barras_no_se_le_registran_codigos_de_barras_entonces_queda_sin_codigos_de_barra_asociados(
        self,
    ):
        """Cuando a un producto existente sin c?digos de barras, no se le registran c?digos de barras, entonces el producto queda con sin c?digos de barra asociados."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()  # Producto sin c?digos de barras

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_adicionados=[],
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 0

    def test_cuando_a_producto_con_codigos_de_barras_no_se_hacen_cambios_entonces_queda_con_los_mismos_codigos_de_barra(
        self,
    ):
        """Cuando a un producto existente con c?digos de barras no se hacen cambios de c?digos de barras, entonces el producto queda los mismos c?digos de barra."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()
        # Crear c?digos de barras existentes
        codigo1 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890123"
        )
        codigo2 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890124"
        )

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        # No enviar c?digos de barras (None o [])
        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_adicionados=None,
            codigos_barra_removidos=None,
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 2
        # Verificar que los IDs originales siguen existiendo
        assert codigos_barra_db.filter(id=codigo1.id).exists()
        assert codigos_barra_db.filter(id=codigo2.id).exists()

    def test_cuando_a_producto_con_codigos_de_barras_se_le_remueven_los_codigos_de_barras_entonces_queda_sin_codigos_de_barra_asociados(
        self,
    ):
        """Cuando a un producto existente con c?digos de barras se le remueven los c?digos de barras, entonces el producto queda con sin c?digos de barra asociados."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()
        # Crear c?digos de barras existentes
        codigo1 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890123"
        )
        codigo2 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890124"
        )

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        # Remover todos los c?digos de barras
        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_removidos=[codigo1.id, codigo2.id],
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 0

    def test_cuando_a_producto_con_dos_codigos_de_barras_se_le_remueve_uno_y_se_registra_uno_nuevo_entonces_queda_con_dos_codigos_de_barra_asociados(
        self,
    ):
        """Cuando a un producto existente con dos c?digos de barras, se le remueve uno de sus c?digos de barras y se le registra un nuevo codigo de barra, entonces el producto queda con dos c?digos de barra asociados, el ya existente y el nuevo."""
        user = self._create_user_with_permissions()
        producto = ProductoFactory()
        # Crear dos c?digos de barras existentes
        codigo1 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890123"
        )
        codigo2 = ProductoCodigoBarraFactory(
            producto=producto, codigo_barra="1234567890124"
        )

        data = self._create_producto_data(producto)
        serializer = ProductoSerializer(instance=producto, data=data)
        serializer.is_valid(raise_exception=True)

        # Remover codigo1 y agregar uno nuevo
        resultado = ProductoService.update_producto(
            user=user,
            producto_id=producto.id,
            serializer=serializer,
            codigos_barra_adicionados=["1234567890125"],  # Nuevo c?digo
            codigos_barra_removidos=[codigo1.id],  # Remover el primero
        )

        assert resultado["message"] == "Producto modificado exitosamente"
        codigos_barra_db = ProductoCodigoBarra.objects.filter(producto=producto)
        assert codigos_barra_db.count() == 2
        # Verificar que codigo2 sigue existiendo
        assert codigos_barra_db.filter(id=codigo2.id).exists()
        # Verificar que el nuevo c?digo fue agregado
        codigos_barra_values = list(
            codigos_barra_db.values_list("codigo_barra", flat=True)
        )
        assert "1234567890125" in codigos_barra_values
        # Verificar que codigo1 fue eliminado
        assert not codigos_barra_db.filter(id=codigo1.id).exists()

    def test_cuando_a_producto_sin_codigos_de_barras_se_le_registra_un_codigo_de_barra_ya_asociado_a_otro_producto_entonces_genera_error_cba_002(
        self,
    ):
        """Cuando a un producto existente sin c?digos de barras se le registra un c?digos de barra ya asociado a otro producto, entonces genera error CBA_002 - C?digo de barras existente."""
        user = self._create_user_with_permissions()

        # Crear un producto existente con un c?digo de barras
        producto_existente = ProductoFactory()
        ProductoCodigoBarraFactory(
            producto=producto_existente, codigo_barra="1234567890123"
        )

        # Intentar agregar el mismo c?digo de barras a otro producto
        producto_nuevo = ProductoFactory()  # Producto sin c?digos de barras

        data = self._create_producto_data(producto_nuevo)
        serializer = ProductoSerializer(instance=producto_nuevo, data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(ProductoValidationError) as exc_info:
            ProductoService.update_producto(
                user=user,
                producto_id=producto_nuevo.id,
                serializer=serializer,
                codigos_barra_adicionados=["1234567890123"],  # C?digo ya usado
            )

        error_message = str(
            exc_info.value.detail.get("errors", [{}])[0].get("message", "")
        )
        assert "ya existe" in error_message.lower()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestProductoServiceCodigosBarraEliminar:
    """Pruebas unitarias para ProductoService.delete_producto con c?digos de barras"""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos para eliminar productos"""
        user = User.objects.create_user(
            username="testuser_producto_delete",
            email="test_producto_delete@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["delete_producto", "view_producto"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def test_cuando_elimina_producto_sin_codigo_de_barras_entonces_elimina_el_producto(
        self,
    ):
        """Cuando elimina un producto sin codigo de barras, entonces elimina el producto."""
        # No necesita configuraci?n de precios para eliminar
        user = self._create_user_with_permissions()
        producto = ProductoFactory()  # Producto sin c?digos de barras

        resultado = ProductoService.delete_producto(user, producto.id)

        assert resultado["message"] == "Producto movido a papelera exitosamente"
        assert not Producto.objects.filter(id=producto.id).exists()

    def test_cuando_elimina_producto_con_codigos_de_barras_entonces_elimina_el_producto_y_no_quedan_registros_de_codigos_de_barra_asociados(
        self,
    ):
        """Cuando elimina un producto con c?digos de barras, entonces elimina el producto y no quedan registros de c?digos de barra asociados al producto."""
        # No necesita configuraci?n de precios para eliminar
        user = self._create_user_with_permissions()
        producto = ProductoFactory()
        # Crear c?digos de barras asociados
        ProductoCodigoBarraFactory(producto=producto, codigo_barra="1234567890123")
        ProductoCodigoBarraFactory(producto=producto, codigo_barra="1234567890124")

        # Verificar que existen c?digos de barras antes de eliminar
        assert ProductoCodigoBarra.objects.filter(producto=producto).count() == 2

        resultado = ProductoService.delete_producto(user, producto.id)

        assert resultado["message"] == "Producto movido a papelera exitosamente"
        assert not Producto.objects.filter(id=producto.id).exists()
        # Verificar que los c?digos de barras fueron eliminados (CASCADE)
        assert ProductoCodigoBarra.objects.filter(producto_id=producto.id).count() == 0
