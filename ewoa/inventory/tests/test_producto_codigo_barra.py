"""
Pruebas unitarias para el modelo ProductoCodigoBarra.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import ProductoCodigoBarra
from ewoa.inventory.tests.factories import ProductoCodigoBarraFactory, ProductoFactory


@pytest.mark.django_db
class TestProductoCodigoBarra(ModelTestMixin, ForeignKeyMixin):
    """Pruebas para el modelo ProductoCodigoBarra."""

    model_class = ProductoCodigoBarra
    factory_class = ProductoCodigoBarraFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "producto codigo barra"
    expected_verbose_name_plural = "productos codigo barra"
    expected_ordering = ["producto", "codigo_barra"]
    expected_db_table = "inp_producto_codigo_barra"

    # Configuración para ForeignKeyMixin
    foreign_key_fields = [
        ("producto", "Producto"),
    ]
    foreign_key_field = "producto"
    related_factory = ProductoFactory

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        if "producto" not in kwargs:
            kwargs["producto"] = ProductoFactory()
        return ProductoCodigoBarraFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_codigo_barra_max_length(self):
        """Prueba que codigo_barra tiene max_length=200."""
        codigo_barra = self._create_test_object()
        field = codigo_barra._meta.get_field("codigo_barra")
        assert field.max_length == 200

    @pytest.mark.field
    def test_codigo_barra_required(self):
        """Prueba que codigo_barra es requerido."""
        with pytest.raises(IntegrityError):
            ProductoCodigoBarra.objects.create(
                producto=ProductoFactory(),
                codigo_barra=None,
            )

    @pytest.mark.field
    def test_codigo_barra_not_blank(self):
        """Prueba que codigo_barra no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = ProductoCodigoBarra(
            producto=ProductoFactory(),
            codigo_barra="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_required(self):
        """Prueba que producto es requerido."""
        with pytest.raises(IntegrityError):
            ProductoCodigoBarra.objects.create(
                codigo_barra="123456789",
                producto=None,
            )

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto tiene on_delete=CASCADE."""
        producto = ProductoFactory()
        codigo_barra = self._create_test_object(producto=producto)

        # Eliminar el producto debe eliminar el código de barras
        producto.delete()
        assert not ProductoCodigoBarra.objects.filter(id=codigo_barra.id).exists()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        producto = ProductoFactory(descripcion="Producto Test")
        codigo_barra = self._create_test_object(
            producto=producto, codigo_barra="123456789"
        )
        expected_str = "Producto Test - 123456789"
        assert str(codigo_barra) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        producto = ProductoFactory(descripcion="Producto Test")
        codigo_barra = self._create_test_object(
            producto=producto, codigo_barra="123456789"
        )
        expected_repr = f"ProductoCodigoBarra(id={codigo_barra.id}, producto=Producto Test, codigo_barra=123456789)"
        assert repr(codigo_barra) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        producto = ProductoFactory(descripcion="Producto Test")
        codigo_barra = self._create_test_object(
            producto=producto, codigo_barra="123456789"
        )
        expected_display = "Producto Test - 123456789"
        assert codigo_barra.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert ProductoCodigoBarra._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert ProductoCodigoBarra._meta.verbose_name == "producto codigo barra"
        assert ProductoCodigoBarra._meta.verbose_name_plural == "productos codigo barra"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto", "codigo_barra"]
        actual_ordering = list(ProductoCodigoBarra._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert ProductoCodigoBarra._meta.db_table == "inp_producto_codigo_barra"

    @pytest.mark.meta
    def test_meta_unique_together(self):
        """Prueba que no hay unique_together (codigo_barra es único a nivel global)."""
        # Según el documento funcional, se removió la llave compuesta
        # y ahora codigo_barra es único a nivel de todo el sistema
        actual_unique_together = list(ProductoCodigoBarra._meta.unique_together)
        assert actual_unique_together == []

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = ProductoCodigoBarra._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields

    # ===== PRUEBAS DE UNICIDAD =====

    @pytest.mark.uniqueness
    def test_codigo_barra_unique_global(self):
        """Prueba que codigo_barra es único a nivel global (no solo por producto)."""
        producto1 = ProductoFactory()
        self._create_test_object(producto=producto1, codigo_barra="123456789")

        # Intentar crear otro código de barras con el mismo valor debe fallar
        # incluso si es para un producto diferente
        producto2 = ProductoFactory()
        with pytest.raises(IntegrityError):
            ProductoCodigoBarra.objects.create(
                producto=producto2,
                codigo_barra="123456789",
            )

    @pytest.mark.uniqueness
    def test_different_producto_same_codigo_barra_not_allowed(self):
        """Prueba que diferentes productos NO pueden tener el mismo código de barras (codigo_barra es único global)."""
        producto1 = ProductoFactory()
        producto2 = ProductoFactory()

        codigo_barra1 = self._create_test_object(
            producto=producto1, codigo_barra="123456789"
        )

        # Intentar crear el mismo código de barras para otro producto debe fallar
        with pytest.raises(IntegrityError):
            self._create_test_object(producto=producto2, codigo_barra="123456789")

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba el related_name de producto."""
        producto = ProductoFactory()
        codigo_barra = self._create_test_object(producto=producto)

        # Verificar que el related_name funciona
        assert codigo_barra in producto.producto_codigo_barra.all()

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba el related_name de ForeignKey."""
        # Crear un Producto y un ProductoCodigoBarra asociado
        producto = ProductoFactory()
        codigo_barra = self._create_test_object(producto=producto)

        # Verificar que el related_name funciona
        assert codigo_barra in producto.producto_codigo_barra.all()

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_codigo_barra_valid_characters(self):
        """Prueba que codigo_barra acepta caracteres válidos."""
        # Código de barras válido
        codigo_barra = self._create_test_object(codigo_barra="123456789")
        assert codigo_barra.codigo_barra == "123456789"

    @pytest.mark.validation
    def test_codigo_barra_max_length_validation(self):
        """Prueba que codigo_barra respeta el max_length."""
        # Crear un código de barras de 200 caracteres (máximo permitido)
        long_codigo = "1" * 200
        codigo_barra = self._create_test_object(codigo_barra=long_codigo)
        assert len(codigo_barra.codigo_barra) == 200


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def codigo_barra_completo():
    """Fixture que crea un código de barras con todos los campos."""
    return ProductoCodigoBarraFactory(
        codigo_barra="12345678901234567890",
    )
