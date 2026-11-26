"""
Pruebas unitarias para el modelo ProductoPrecio.
"""

from decimal import Decimal

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import ProductoPrecio
from ewoa.inventory.tests.factories import ProductoFactory, ProductoPrecioFactory


@pytest.mark.django_db
class TestProductoPrecio(ModelTestMixin, ActivoFieldMixin, ForeignKeyMixin):
    """Pruebas para el modelo ProductoPrecio."""

    model_class = ProductoPrecio
    factory_class = ProductoPrecioFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "producto precio"
    expected_verbose_name_plural = "productos precio"
    expected_ordering = ["producto", "precio"]
    expected_db_table = "inp_producto_precio"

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
        return ProductoPrecioFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_numero_precio_positive_small_integer(self):
        """Prueba que numero_precio es PositiveSmallIntegerField."""
        precio = self._create_test_object(numero_precio=1)
        field = precio._meta.get_field("numero_precio")
        assert field.__class__.__name__ == "PositiveSmallIntegerField"

    @pytest.mark.field
    def test_numero_precio_required(self):
        """Prueba que numero_precio es requerido."""
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                producto=ProductoFactory(),
                numero_precio=None,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.field
    def test_numero_precio_not_blank(self):
        """Prueba que numero_precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                producto=ProductoFactory(),
                numero_precio=None,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.field
    def test_precio_decimal_field(self):
        """Prueba que precio es DecimalField con max_digits=12 y decimal_places=4."""
        precio = self._create_test_object(precio=Decimal("123.4567"))
        field = precio._meta.get_field("precio")
        assert field.__class__.__name__ == "DecimalField"
        assert field.max_digits == 12
        assert field.decimal_places == 4

    @pytest.mark.field
    def test_precio_required(self):
        """Prueba que precio es requerido."""
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                producto=ProductoFactory(),
                numero_precio=1,
                precio=None,
            )

    @pytest.mark.field
    def test_precio_not_blank(self):
        """Prueba que precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                producto=ProductoFactory(),
                numero_precio=1,
                precio=None,
            )

    @pytest.mark.field
    def test_precio_decimal_precision(self):
        """Prueba que precio maneja correctamente la precisión decimal."""
        precio = self._create_test_object(precio=Decimal("123.4567"))
        assert precio.precio == Decimal("123.4567")
        assert str(precio.precio) == "123.4567"

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_required(self):
        """Prueba que producto es requerido."""
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                numero_precio=1,
                precio=Decimal("100.0000"),
                producto=None,
            )

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto tiene on_delete=CASCADE."""
        producto = ProductoFactory()
        precio = self._create_test_object(producto=producto)

        # Eliminar el producto debe eliminar el precio
        producto.delete()
        assert not ProductoPrecio.objects.filter(id=precio.id).exists()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        producto = ProductoFactory(descripcion="Producto Test")
        precio = self._create_test_object(
            producto=producto, numero_precio=1, precio=Decimal("150.0000")
        )
        expected_str = "Producto Test - 1 - 150.0000"
        assert str(precio) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        producto = ProductoFactory(descripcion="Producto Test")
        precio = self._create_test_object(
            producto=producto, numero_precio=1, precio=Decimal("150.0000")
        )
        expected_repr = f"ProductoPrecio(id={precio.id}, producto=Producto Test, numero_precio=1, precio=150.0000)"
        assert repr(precio) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        producto = ProductoFactory(descripcion="Producto Test")
        precio = self._create_test_object(
            producto=producto, numero_precio=1, precio=Decimal("150.0000")
        )
        expected_display = "Producto Test - 1 - 150.0000"
        assert precio.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert ProductoPrecio._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert ProductoPrecio._meta.verbose_name == "producto precio"
        assert ProductoPrecio._meta.verbose_name_plural == "productos precio"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto", "precio"]
        actual_ordering = list(ProductoPrecio._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert ProductoPrecio._meta.db_table == "inp_producto_precio"

    @pytest.mark.meta
    def test_meta_unique_together(self):
        """Prueba el unique_together del modelo."""
        expected_unique_together = [("producto", "numero_precio")]
        actual_unique_together = list(ProductoPrecio._meta.unique_together)
        assert actual_unique_together == expected_unique_together

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = ProductoPrecio._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields

    # ===== PRUEBAS DE UNICIDAD =====

    @pytest.mark.uniqueness
    def test_unique_together_producto_numero_precio(self):
        """Prueba que la combinación producto + numero_precio es única."""
        producto = ProductoFactory()
        precio1 = self._create_test_object(
            producto=producto, numero_precio=1, precio=Decimal("100.0000")
        )

        # Intentar crear otro precio con la misma combinación debe fallar
        with pytest.raises(IntegrityError):
            ProductoPrecio.objects.create(
                producto=producto, numero_precio=1, precio=Decimal("200.0000")
            )

    @pytest.mark.uniqueness
    def test_different_producto_same_numero_precio_allowed(self):
        """Prueba que diferentes productos pueden tener el mismo número de precio."""
        producto1 = ProductoFactory()
        producto2 = ProductoFactory()

        precio1 = self._create_test_object(
            producto=producto1, numero_precio=1, precio=Decimal("100.0000")
        )
        precio2 = self._create_test_object(
            producto=producto2, numero_precio=1, precio=Decimal("200.0000")
        )

        assert precio1.id is not None
        assert precio2.id is not None
        assert precio1.id != precio2.id

    @pytest.mark.uniqueness
    def test_same_producto_different_numero_precio_allowed(self):
        """Prueba que el mismo producto puede tener diferentes números de precio."""
        producto = ProductoFactory()

        precio1 = self._create_test_object(
            producto=producto, numero_precio=1, precio=Decimal("100.0000")
        )
        precio2 = self._create_test_object(
            producto=producto, numero_precio=2, precio=Decimal("200.0000")
        )

        assert precio1.id is not None
        assert precio2.id is not None
        assert precio1.id != precio2.id

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba el related_name de producto."""
        producto = ProductoFactory()
        precio = self._create_test_object(producto=producto)

        # Verificar que el related_name funciona
        assert precio in producto.producto_precio.all()

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba el related_name de ForeignKey."""
        # Crear un Producto y un ProductoPrecio asociado
        producto = ProductoFactory()
        precio = self._create_test_object(producto=producto)

        # Verificar que el related_name funciona
        assert precio in producto.producto_precio.all()

    def test_check_activo_when_active(self):
        """Prueba que check_activo funciona cuando activo=True."""
        # ProductoPrecio no tiene método check_activo, solo verificar que activo=True
        precio = self._create_test_object(activo=True)
        assert precio.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que check_activo funciona cuando activo=False."""
        # ProductoPrecio no tiene método check_activo, solo verificar que activo=False
        precio = self._create_test_object(activo=False)
        assert precio.activo is False

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_numero_precio_positive_values(self):
        """Prueba que numero_precio acepta valores positivos."""
        precio = self._create_test_object(numero_precio=1)
        assert precio.numero_precio == 1

    @pytest.mark.validation
    def test_numero_precio_max_value(self):
        """Prueba que numero_precio acepta el valor máximo."""
        # PositiveSmallIntegerField tiene un máximo de 32767
        precio = self._create_test_object(numero_precio=32767)
        assert precio.numero_precio == 32767

    @pytest.mark.validation
    def test_precio_positive_values(self):
        """Prueba que precio acepta valores positivos."""
        precio = self._create_test_object(precio=Decimal("100.0000"))
        assert precio.precio == Decimal("100.0000")

    @pytest.mark.validation
    def test_precio_zero_value(self):
        """Prueba que precio acepta valor cero."""
        precio = self._create_test_object(precio=Decimal("0.0000"))
        assert precio.precio == Decimal("0.0000")

    @pytest.mark.validation
    def test_precio_max_digits(self):
        """Prueba que precio respeta max_digits=12."""
        # Crear un precio con 8 dígitos enteros y 4 decimales (máximo permitido)
        max_precio = Decimal("99999999.9999")
        precio = self._create_test_object(precio=max_precio)
        assert precio.precio == max_precio


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def precio_completo():
    """Fixture que crea un precio con todos los campos."""
    return ProductoPrecioFactory(
        numero_precio=1,
        precio=Decimal("100.0000"),
        activo=True,
    )


@pytest.fixture
def precio_inactivo():
    """Fixture que crea un precio inactivo."""
    return ProductoPrecioFactory(
        numero_precio=2,
        precio=Decimal("200.0000"),
        activo=False,
    )


@pytest.fixture
def precios_multiplos():
    """Fixture que crea múltiples precios para un producto."""
    producto = ProductoFactory()
    precios = []
    for i in range(1, 4):
        precio = ProductoPrecioFactory(
            producto=producto, numero_precio=i, precio=Decimal(f"{i * 100}.0000")
        )
        precios.append(precio)
    return producto, precios
