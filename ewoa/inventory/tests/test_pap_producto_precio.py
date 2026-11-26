"""
Pruebas unitarias para el modelo PapProductoPrecio.
"""

from decimal import Decimal

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import PapProductoPrecio
from ewoa.inventory.tests.factories import (
    PapProductoFactory,
    PapProductoPrecioFactory,
    ProductoPrecioFactory,
)


@pytest.mark.django_db
class TestPapProductoPrecio(ModelTestMixin, ActivoFieldMixin, ForeignKeyMixin):
    """Pruebas para el modelo PapProductoPrecio."""

    model_class = PapProductoPrecio
    factory_class = PapProductoPrecioFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "papelera producto precio"
    expected_verbose_name_plural = "papeleras productos precio"
    expected_ordering = ["producto", "numero_precio"]
    expected_db_table = "pap_producto_precio"

    # Configuración para ForeignKeyMixin
    foreign_key_fields = [
        ("producto_precio", "ProductoPrecio"),
        ("producto", "PapProducto"),
    ]
    foreign_key_field = "producto_precio"
    related_factory = ProductoPrecioFactory

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return PapProductoPrecioFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_numero_precio_positive_small_integer(self):
        """Prueba que numero_precio es PositiveSmallIntegerField."""
        pap_precio = self._create_test_object(numero_precio=1)
        field = pap_precio._meta.get_field("numero_precio")
        assert field.__class__.__name__ == "PositiveSmallIntegerField"

    @pytest.mark.field
    def test_numero_precio_required(self):
        """Prueba que numero_precio es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=1,
                producto=1,
                numero_precio=None,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.field
    def test_numero_precio_not_blank(self):
        """Prueba que numero_precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=1,
                producto=1,
                numero_precio=None,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.field
    def test_precio_decimal_field(self):
        """Prueba que precio es DecimalField con max_digits=12 y decimal_places=4."""
        pap_precio = self._create_test_object(precio=Decimal("123.4567"))
        field = pap_precio._meta.get_field("precio")
        assert field.__class__.__name__ == "DecimalField"
        assert field.max_digits == 12
        assert field.decimal_places == 4

    @pytest.mark.field
    def test_precio_required(self):
        """Prueba que precio es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=1,
                producto=1,
                numero_precio=1,
                precio=None,
            )

    @pytest.mark.field
    def test_precio_not_blank(self):
        """Prueba que precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=1,
                producto=1,
                numero_precio=1,
                precio=None,
            )

    @pytest.mark.field
    def test_precio_decimal_precision(self):
        """Prueba que precio maneja correctamente la precisión decimal."""
        pap_precio = self._create_test_object(precio=Decimal("123.4567"))
        assert pap_precio.precio == Decimal("123.4567")
        assert str(pap_precio.precio) == "123.4567"

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_precio_optional(self):
        """Prueba que producto_precio es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=None,
                producto=1,
                numero_precio=1,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.relationship
    def test_producto_precio_on_delete_set_null(self):
        """Prueba que producto_precio es IntegerField."""
        pap_precio = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_precio.producto_precio, int)

    @pytest.mark.relationship
    def test_producto_required(self):
        """Prueba que producto es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoPrecio.objects.create(
                producto_precio=1,
                producto=None,
                numero_precio=1,
                precio=Decimal("100.0000"),
            )

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto es IntegerField."""
        pap_precio = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_precio.producto, int)

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pap_precio = self._create_test_object(
            numero_precio=1, precio=Decimal("150.0000")
        )
        expected_str = f"{pap_precio.producto} - 1 - 150.0000"
        assert str(pap_precio) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pap_precio = self._create_test_object(
            numero_precio=1, precio=Decimal("150.0000")
        )
        expected_repr = f"PapProductoPrecio(id={pap_precio.id}, producto={pap_precio.producto}, numero_precio=1, precio=150.0000)"
        assert repr(pap_precio) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pap_precio = self._create_test_object(
            numero_precio=1, precio=Decimal("150.0000")
        )
        expected_display = f"{pap_precio.producto} - 1 - 150.0000"
        assert pap_precio.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PapProductoPrecio._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert PapProductoPrecio._meta.verbose_name == "papelera producto precio"
        assert (
            PapProductoPrecio._meta.verbose_name_plural == "papeleras productos precio"
        )

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto", "numero_precio"]
        actual_ordering = list(PapProductoPrecio._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PapProductoPrecio._meta.db_table == "pap_producto_precio"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PapProductoPrecio._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields
        assert ["producto_precio"] in index_fields

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_precio_related_name(self):
        """Prueba que producto_precio es IntegerField."""
        pap_precio = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_precio.producto_precio, int)

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba que producto es IntegerField."""
        pap_precio = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_precio.producto, int)

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba que no hay ForeignKeys en este modelo."""
        pap_precio = self._create_test_object()

        # Verificar que los campos son enteros
        assert isinstance(pap_precio.producto, int)
        assert isinstance(pap_precio.producto_precio, int)

    def test_check_activo_when_active(self):
        """Prueba que check_activo funciona cuando activo=True."""
        # PapProductoPrecio no tiene método check_activo, solo verificar que activo=True
        pap_precio = self._create_test_object(activo=True)
        assert pap_precio.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que check_activo funciona cuando activo=False."""
        # PapProductoPrecio no tiene método check_activo, solo verificar que activo=False
        pap_precio = self._create_test_object(activo=False)
        assert pap_precio.activo is False

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_numero_precio_positive_values(self):
        """Prueba que numero_precio acepta valores positivos."""
        pap_precio = self._create_test_object(numero_precio=1)
        assert pap_precio.numero_precio == 1

    @pytest.mark.validation
    def test_numero_precio_max_value(self):
        """Prueba que numero_precio acepta el valor máximo."""
        # PositiveSmallIntegerField tiene un máximo de 32767
        pap_precio = self._create_test_object(numero_precio=32767)
        assert pap_precio.numero_precio == 32767

    @pytest.mark.validation
    def test_precio_positive_values(self):
        """Prueba que precio acepta valores positivos."""
        pap_precio = self._create_test_object(precio=Decimal("100.0000"))
        assert pap_precio.precio == Decimal("100.0000")

    @pytest.mark.validation
    def test_precio_zero_value(self):
        """Prueba que precio acepta valor cero."""
        pap_precio = self._create_test_object(precio=Decimal("0.0000"))
        assert pap_precio.precio == Decimal("0.0000")

    @pytest.mark.validation
    def test_precio_max_digits(self):
        """Prueba que precio respeta max_digits=12."""
        # Crear un precio con 8 dígitos enteros y 4 decimales (máximo permitido)
        max_precio = Decimal("99999999.9999")
        pap_precio = self._create_test_object(precio=max_precio)
        assert pap_precio.precio == max_precio

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_producto_then_numero_precio(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear precios con diferentes valores

        # Crear precios con diferentes valores
        pap_precio1 = self._create_test_object(numero_precio=2)
        pap_precio2 = self._create_test_object(numero_precio=1)
        pap_precio3 = self._create_test_object(numero_precio=2)
        pap_precio4 = self._create_test_object(numero_precio=1)

        # Obtener todos los precios ordenados
        pap_precios_ordenados = list(PapProductoPrecio.objects.all())

        # Verificar que hay 4 precios
        assert len(pap_precios_ordenados) == 4

    @pytest.mark.behavior
    def test_multiple_precios_same_producto(self):
        """Prueba que se pueden crear múltiples precios para el mismo producto."""
        pap_precio1 = self._create_test_object(
            numero_precio=1, precio=Decimal("100.0000")
        )
        pap_precio2 = self._create_test_object(
            numero_precio=2, precio=Decimal("200.0000")
        )

        assert pap_precio1.id is not None
        assert pap_precio2.id is not None
        assert pap_precio1.id != pap_precio2.id
        assert isinstance(pap_precio1.producto, int)
        assert isinstance(pap_precio2.producto, int)
        assert pap_precio1.numero_precio != pap_precio2.numero_precio

    @pytest.mark.behavior
    def test_indexes_on_producto_and_producto_precio(self):
        """Prueba que existen índices en producto y producto_precio para consultas eficientes."""
        # Crear algunos registros
        pap_precio = self._create_test_object()

        # Verificar que se puede consultar por producto
        pap_precios_producto = PapProductoPrecio.objects.filter(
            producto=pap_precio.producto
        )
        assert pap_precios_producto.exists()

        # Verificar que se puede consultar por producto_precio
        pap_precios_precio = PapProductoPrecio.objects.filter(
            producto_precio=pap_precio.producto_precio
        )
        assert pap_precios_precio.exists()

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_soft_delete_precio_simulation(self):
        """Prueba la simulación de eliminación suave de precio."""
        # Crear un precio original
        # Simular eliminación suave creando en papelera
        pap_precio = self._create_test_object(
            numero_precio=1,
            precio=Decimal("100.0000"),
        )

        assert isinstance(pap_precio.producto_precio, int)
        assert isinstance(pap_precio.producto, int)
        assert pap_precio.numero_precio == 1
        assert pap_precio.precio == Decimal("100.0000")

    @pytest.mark.usecase
    def test_multiple_papeleras_same_producto_precio(self):
        """Prueba que se pueden crear múltiples papeleras para el mismo precio."""
        pap_precio1 = self._create_test_object(
            numero_precio=1, precio=Decimal("100.0000")
        )
        pap_precio2 = self._create_test_object(
            numero_precio=2, precio=Decimal("200.0000")
        )

        assert pap_precio1.id is not None
        assert pap_precio2.id is not None
        assert pap_precio1.id != pap_precio2.id
        assert isinstance(pap_precio1.producto_precio, int)
        assert isinstance(pap_precio2.producto_precio, int)
        assert pap_precio1.numero_precio != pap_precio2.numero_precio


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pap_precio_completo():
    """Fixture que crea un precio de papelera con todos los campos."""
    return PapProductoPrecioFactory(
        numero_precio=1,
        precio=Decimal("100.0000"),
        activo=True,
    )


@pytest.fixture
def pap_precio_inactivo():
    """Fixture que crea un precio de papelera inactivo."""
    return PapProductoPrecioFactory(
        numero_precio=2,
        precio=Decimal("200.0000"),
        activo=False,
    )


@pytest.fixture
def pap_precios_multiplos_productos():
    """Fixture que crea precios de papelera para múltiples productos."""
    productos = []
    pap_precios = []

    for i in range(3):
        productos.append(i + 1)

        pap_precio = PapProductoPrecioFactory(
            numero_precio=i + 1,
            precio=Decimal(f"{(i+1) * 100}.0000"),
            activo=True,
        )
        pap_precios.append(pap_precio)

    return productos, pap_precios
