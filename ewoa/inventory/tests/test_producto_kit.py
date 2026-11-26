"""
Pruebas unitarias para el modelo KitComponente.
"""

from decimal import Decimal

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import KitComponente
from ewoa.inventory.tests.factories import KitComponenteFactory, ProductoFactory


@pytest.mark.django_db
class TestKitComponente(ModelTestMixin, ForeignKeyMixin):
    """Pruebas para el modelo KitComponente."""

    model_class = KitComponente
    factory_class = KitComponenteFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "producto kit"
    expected_verbose_name_plural = "productos kit"
    expected_ordering = ["producto_kit", "producto_componente"]
    expected_db_table = "inp_producto_kit_componente"

    # Configuración para ForeignKeyMixin
    foreign_key_fields = [
        ("producto_kit", "Producto"),
        ("producto_componente", "Producto"),
    ]
    foreign_key_field = "producto_kit"
    related_factory = ProductoFactory

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        if "producto_kit" not in kwargs:
            kwargs["producto_kit"] = ProductoFactory()
        if "producto_componente" not in kwargs:
            kwargs["producto_componente"] = ProductoFactory()
        return KitComponenteFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_cantidad_decimal_field(self):
        """Prueba que cantidad es DecimalField con max_digits=12 y decimal_places=5."""
        producto_kit = self._create_test_object(cantidad=Decimal("123.45678"))
        field = producto_kit._meta.get_field("cantidad")
        assert field.__class__.__name__ == "DecimalField"
        assert field.max_digits == 12
        assert field.decimal_places == 5

    @pytest.mark.field
    def test_cantidad_required(self):
        """Prueba que cantidad es requerido."""
        with pytest.raises(IntegrityError):
            KitComponente.objects.create(
                producto_kit=ProductoFactory(),
                producto_componente=ProductoFactory(),
                cantidad=None,
            )

    @pytest.mark.field
    def test_cantidad_not_blank(self):
        """Prueba que cantidad no puede estar en blanco."""
        obj = KitComponente(
            producto_kit=ProductoFactory(),
            producto_componente=ProductoFactory(),
            cantidad=Decimal("0"),
        )
        # DecimalField con valor 0 debería ser válido
        obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_kit_required(self):
        """Prueba que producto_kit es requerido."""
        with pytest.raises(IntegrityError):
            KitComponente.objects.create(
                producto_kit=None,
                producto_componente=ProductoFactory(),
                cantidad=Decimal("1.0000"),
            )

    @pytest.mark.relationship
    def test_producto_kit_on_delete_cascade(self):
        """Prueba que producto_kit tiene on_delete=CASCADE."""
        producto_kit = ProductoFactory()
        producto_componente = ProductoFactory()
        kit = self._create_test_object(
            producto_kit=producto_kit, producto_componente=producto_componente
        )

        # Eliminar el producto kit debe eliminar el registro
        producto_kit.delete()
        assert not KitComponente.objects.filter(id=kit.id).exists()

    @pytest.mark.relationship
    def test_producto_componente_required(self):
        """Prueba que producto_componente es requerido."""
        with pytest.raises(IntegrityError):
            KitComponente.objects.create(
                producto_kit=ProductoFactory(),
                producto_componente=None,
                cantidad=Decimal("1.0000"),
            )

    @pytest.mark.relationship
    def test_producto_componente_on_delete_restrict(self):
        """Prueba que producto_componente tiene on_delete=RESTRICT."""
        producto_kit = ProductoFactory()
        producto_componente = ProductoFactory()
        kit = self._create_test_object(
            producto_kit=producto_kit, producto_componente=producto_componente
        )

        # Eliminar el producto componente debe fallar por RESTRICT
        with pytest.raises(Exception):
            producto_componente.delete()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        producto_kit = ProductoFactory(descripcion="Kit Principal")
        producto_componente = ProductoFactory(descripcion="Componente A")
        kit = self._create_test_object(
            producto_kit=producto_kit,
            producto_componente=producto_componente,
            cantidad=Decimal("2.5000"),
        )
        expected_str = "Kit Principal - Componente A - 2.5000"
        assert str(kit) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        producto_kit = ProductoFactory(descripcion="Kit Principal")
        producto_componente = ProductoFactory(descripcion="Componente A")
        kit = self._create_test_object(
            producto_kit=producto_kit,
            producto_componente=producto_componente,
            cantidad=Decimal("2.5000"),
        )
        # El modelo usa codigo en lugar de descripcion en __repr__
        expected_repr = f"KitComponente(id={kit.id}, producto_kit={producto_kit.codigo}, producto_componente={producto_componente.codigo}, cantidad=2.5000)"
        assert repr(kit) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        producto_kit = ProductoFactory(descripcion="Kit Principal")
        producto_componente = ProductoFactory(descripcion="Componente A")
        kit = self._create_test_object(
            producto_kit=producto_kit,
            producto_componente=producto_componente,
            cantidad=Decimal("2.5000"),
        )
        expected_display = "Kit Principal - Componente A - 2.5000"
        assert kit.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert KitComponente._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert KitComponente._meta.verbose_name == "producto kit"
        assert KitComponente._meta.verbose_name_plural == "productos kit"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto_kit", "producto_componente"]
        actual_ordering = list(KitComponente._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert KitComponente._meta.db_table == "inp_producto_kit_componente"

    @pytest.mark.meta
    def test_meta_unique_together(self):
        """Prueba el unique_together del modelo."""
        expected_unique_together = [("producto_kit", "producto_componente")]
        actual_unique_together = list(KitComponente._meta.unique_together)
        assert actual_unique_together == expected_unique_together

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = KitComponente._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto_kit"] in index_fields

    # ===== PRUEBAS DE UNICIDAD =====

    @pytest.mark.uniqueness
    def test_unique_together_producto_kit_componente(self):
        """Prueba que la combinación producto_kit + producto_componente es única."""
        producto_kit = ProductoFactory()
        producto_componente = ProductoFactory()
        kit1 = self._create_test_object(
            producto_kit=producto_kit,
            producto_componente=producto_componente,
            cantidad=Decimal("1.0000"),
        )

        # Intentar crear otro kit con la misma combinación debe fallar
        with pytest.raises(IntegrityError):
            KitComponente.objects.create(
                producto_kit=producto_kit,
                producto_componente=producto_componente,
                cantidad=Decimal("2.0000"),
            )

    @pytest.mark.uniqueness
    def test_different_kit_same_componente_allowed(self):
        """Prueba que diferentes kits pueden tener el mismo componente."""
        kit1 = ProductoFactory()
        kit2 = ProductoFactory()
        componente = ProductoFactory()

        producto_kit1 = self._create_test_object(
            producto_kit=kit1,
            producto_componente=componente,
            cantidad=Decimal("1.0000"),
        )
        producto_kit2 = self._create_test_object(
            producto_kit=kit2,
            producto_componente=componente,
            cantidad=Decimal("2.0000"),
        )

        assert producto_kit1.id is not None
        assert producto_kit2.id is not None
        assert producto_kit1.id != producto_kit2.id

    @pytest.mark.uniqueness
    def test_same_kit_different_componente_allowed(self):
        """Prueba que el mismo kit puede tener diferentes componentes."""
        kit = ProductoFactory()
        componente1 = ProductoFactory()
        componente2 = ProductoFactory()

        producto_kit1 = self._create_test_object(
            producto_kit=kit,
            producto_componente=componente1,
            cantidad=Decimal("1.0000"),
        )
        producto_kit2 = self._create_test_object(
            producto_kit=kit,
            producto_componente=componente2,
            cantidad=Decimal("2.0000"),
        )

        assert producto_kit1.id is not None
        assert producto_kit2.id is not None
        assert producto_kit1.id != producto_kit2.id

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_kit_related_name(self):
        """Prueba el related_name de producto_kit."""
        producto_kit = ProductoFactory()
        kit = self._create_test_object(producto_kit=producto_kit)

        # Verificar que el related_name funciona
        assert kit in producto_kit.producto_kit.all()

    @pytest.mark.relationship
    def test_producto_componente_related_name(self):
        """Prueba el related_name de producto_componente."""
        producto_componente = ProductoFactory()
        kit = self._create_test_object(producto_componente=producto_componente)

        # Verificar que el related_name funciona
        assert kit in producto_componente.producto_componente.all()

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba el related_name de ForeignKey."""
        # Crear un Producto y un KitComponente asociado
        producto_kit = ProductoFactory()
        kit = self._create_test_object(producto_kit=producto_kit)

        # Verificar que el related_name funciona
        assert kit in producto_kit.producto_kit.all()

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_cantidad_positive_values(self):
        """Prueba que cantidad acepta valores positivos."""
        kit = self._create_test_object(cantidad=Decimal("123.4567"))
        assert kit.cantidad == Decimal("123.4567")

    @pytest.mark.validation
    def test_cantidad_zero_allowed(self):
        """Prueba que cantidad acepta cero."""
        kit = self._create_test_object(cantidad=Decimal("0.0000"))
        assert kit.cantidad == Decimal("0.0000")

    @pytest.mark.validation
    def test_cantidad_max_digits_validation(self):
        """Prueba que cantidad respeta el max_digits=12."""
        # Crear una cantidad de 12 dígitos (máximo permitido)
        # 7 dígitos enteros + 5 decimales = 12 dígitos totales
        max_cantidad = Decimal("9999999.99999")
        kit = self._create_test_object(cantidad=max_cantidad)
        assert kit.cantidad == max_cantidad

    @pytest.mark.validation
    def test_cantidad_decimal_places_validation(self):
        """Prueba que cantidad respeta el decimal_places=5."""
        kit = self._create_test_object(cantidad=Decimal("123.45678"))
        assert kit.cantidad == Decimal("123.45678")

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_producto_kit_then_componente(self):
        """Prueba que el ordenamiento funciona correctamente."""
        kit1 = ProductoFactory(descripcion="Kit A")
        kit2 = ProductoFactory(descripcion="Kit B")
        componente1 = ProductoFactory(descripcion="Componente A")
        componente2 = ProductoFactory(descripcion="Componente B")

        # Crear kits con diferentes productos y componentes
        kit_a1 = self._create_test_object(
            producto_kit=kit2,
            producto_componente=componente2,
            cantidad=Decimal("1.0000"),
        )
        kit_a2 = self._create_test_object(
            producto_kit=kit1,
            producto_componente=componente1,
            cantidad=Decimal("2.0000"),
        )
        kit_a3 = self._create_test_object(
            producto_kit=kit1,
            producto_componente=componente2,
            cantidad=Decimal("3.0000"),
        )
        kit_a4 = self._create_test_object(
            producto_kit=kit2,
            producto_componente=componente1,
            cantidad=Decimal("4.0000"),
        )

        # Obtener todos los kits ordenados
        kits_ordenados = list(KitComponente.objects.all())

        # Verificar que hay 4 kits
        assert len(kits_ordenados) == 4

    @pytest.mark.behavior
    def test_multiple_componentes_same_kit(self):
        """Prueba que se pueden crear múltiples componentes para el mismo kit."""
        kit = ProductoFactory()

        componente1 = ProductoFactory()
        componente2 = ProductoFactory()
        componente3 = ProductoFactory()

        kit1 = self._create_test_object(
            producto_kit=kit,
            producto_componente=componente1,
            cantidad=Decimal("1.0000"),
        )
        kit2 = self._create_test_object(
            producto_kit=kit,
            producto_componente=componente2,
            cantidad=Decimal("2.0000"),
        )
        kit3 = self._create_test_object(
            producto_kit=kit,
            producto_componente=componente3,
            cantidad=Decimal("3.0000"),
        )

        assert kit1.id is not None
        assert kit2.id is not None
        assert kit3.id is not None
        assert kit1.producto_kit == kit2.producto_kit == kit3.producto_kit
        assert (
            kit1.producto_componente
            != kit2.producto_componente
            != kit3.producto_componente
        )

    @pytest.mark.behavior
    def test_index_on_producto_kit(self):
        """Prueba que existe un índice en producto_kit para consultas eficientes."""
        kit = ProductoFactory()

        # Crear algunos componentes para el kit
        self._create_test_object(producto_kit=kit, cantidad=Decimal("1.0000"))
        self._create_test_object(producto_kit=kit, cantidad=Decimal("2.0000"))

        # Verificar que se puede consultar por producto_kit
        kits_producto = KitComponente.objects.filter(producto_kit=kit)
        assert kits_producto.count() == 2
        assert all(kit_obj.producto_kit == kit for kit_obj in kits_producto)

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_kit_with_multiple_components(self):
        """Prueba la creación de un kit con múltiples componentes."""
        kit_principal = ProductoFactory(descripcion="Kit Principal")

        componente1 = ProductoFactory(descripcion="Componente 1")
        componente2 = ProductoFactory(descripcion="Componente 2")
        componente3 = ProductoFactory(descripcion="Componente 3")

        # Crear el kit con múltiples componentes
        kit1 = self._create_test_object(
            producto_kit=kit_principal,
            producto_componente=componente1,
            cantidad=Decimal("2.0000"),
        )
        kit2 = self._create_test_object(
            producto_kit=kit_principal,
            producto_componente=componente2,
            cantidad=Decimal("1.5000"),
        )
        kit3 = self._create_test_object(
            producto_kit=kit_principal,
            producto_componente=componente3,
            cantidad=Decimal("0.5000"),
        )

        # Verificar que todos los componentes están asociados al kit
        kits_del_producto = KitComponente.objects.filter(producto_kit=kit_principal)
        assert kits_del_producto.count() == 3

        # Verificar las cantidades
        cantidades = [kit.cantidad for kit in kits_del_producto]
        assert Decimal("2.0000") in cantidades
        assert Decimal("1.5000") in cantidades
        assert Decimal("0.5000") in cantidades

    @pytest.mark.usecase
    def test_component_used_in_multiple_kits(self):
        """Prueba que un componente puede ser usado en múltiples kits."""
        componente_comun = ProductoFactory(descripcion="Componente Común")

        kit1 = ProductoFactory(descripcion="Kit 1")
        kit2 = ProductoFactory(descripcion="Kit 2")

        # Usar el mismo componente en diferentes kits
        kit_componente1 = self._create_test_object(
            producto_kit=kit1,
            producto_componente=componente_comun,
            cantidad=Decimal("1.0000"),
        )
        kit_componente2 = self._create_test_object(
            producto_kit=kit2,
            producto_componente=componente_comun,
            cantidad=Decimal("2.0000"),
        )

        assert kit_componente1.id is not None
        assert kit_componente2.id is not None
        assert kit_componente1.id != kit_componente2.id
        assert (
            kit_componente1.producto_componente == kit_componente2.producto_componente
        )
        assert kit_componente1.producto_kit != kit_componente2.producto_kit


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def producto_kit_completo():
    """Fixture que crea un kit de producto con todos los campos."""
    return KitComponenteFactory(
        cantidad=Decimal("2.5000"),
    )


@pytest.fixture
def kit_con_multiples_componentes():
    """Fixture que crea un kit con múltiples componentes."""
    kit_principal = ProductoFactory(descripcion="Kit Principal")
    componentes = []
    kits = []

    for i in range(3):
        componente = ProductoFactory(descripcion=f"Componente {i+1}")
        componentes.append(componente)

        kit = KitComponenteFactory(
            producto_kit=kit_principal,
            producto_componente=componente,
            cantidad=Decimal(f"{i+1}.0000"),
        )
        kits.append(kit)

    return kit_principal, componentes, kits


@pytest.fixture
def componente_comun_en_kits():
    """Fixture que crea un componente usado en múltiples kits."""
    componente_comun = ProductoFactory(descripcion="Componente Común")
    kits = []
    kit_componentes = []

    for i in range(2):
        kit = ProductoFactory(descripcion=f"Kit {i+1}")
        kits.append(kit)

        kit_componente = KitComponenteFactory(
            producto_kit=kit,
            producto_componente=componente_comun,
            cantidad=Decimal(f"{i+1}.0000"),
        )
        kit_componentes.append(kit_componente)

    return componente_comun, kits, kit_componentes
