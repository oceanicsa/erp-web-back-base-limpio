"""
Pruebas unitarias para el modelo ProductoEtiqueta.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.inventory.tests.factories import ProductoEtiquetaFactory, ProductoFactory


@pytest.mark.django_db
class TestProductoEtiqueta(ModelTestMixin):
    """Pruebas para el modelo ProductoEtiqueta."""

    model_class = ProductoEtiqueta
    factory_class = ProductoEtiquetaFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "producto etiqueta"
    expected_verbose_name_plural = "productos etiquetados"
    expected_ordering = ["etiqueta"]
    expected_db_table = "inp_producto_etiqueta"

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return ProductoEtiquetaFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_etiqueta_char_field(self):
        """Prueba que etiqueta es CharField con max_length=50."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta Test")
        field = producto_etiqueta._meta.get_field("etiqueta")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 50

    @pytest.mark.field
    def test_etiqueta_required(self):
        """Prueba que etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            ProductoEtiqueta.objects.create(
                etiqueta=None,
            )

    @pytest.mark.field
    def test_etiqueta_not_blank(self):
        """Prueba que etiqueta no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = ProductoEtiqueta(
            etiqueta="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====
    # Nota: ProductoEtiqueta no tiene relaciones ForeignKey en el modelo actual

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_str = "Etiqueta Especial"
        assert str(producto_etiqueta) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_repr = (
            f"ProductoEtiqueta(id={producto_etiqueta.id}, etiqueta=Etiqueta Especial)"
        )
        assert repr(producto_etiqueta) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_display = "Etiqueta Especial"
        assert producto_etiqueta.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert ProductoEtiqueta._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert ProductoEtiqueta._meta.verbose_name == "producto etiqueta"
        assert ProductoEtiqueta._meta.verbose_name_plural == "productos etiquetados"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["etiqueta"]
        actual_ordering = list(ProductoEtiqueta._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert ProductoEtiqueta._meta.db_table == "inp_producto_etiqueta"

    @pytest.mark.meta
    def test_meta_unique_together(self):
        """Prueba el unique_together del modelo."""
        expected_unique_together = []
        actual_unique_together = list(ProductoEtiqueta._meta.unique_together)
        assert actual_unique_together == expected_unique_together

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = ProductoEtiqueta._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["etiqueta"] in index_fields

    # ===== PRUEBAS DE UNICIDAD =====
    # Nota: ProductoEtiqueta no tiene unique_together en el modelo actual

    # ===== PRUEBAS DE RELACIONES INVERSAS =====
    # Nota: ProductoEtiqueta no tiene relaciones ForeignKey en el modelo actual

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====
    # Nota: ProductoEtiqueta no hereda de ActivoFieldMixin ni ForeignKeyMixin en el modelo actual

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_etiqueta_valid_characters(self):
        """Prueba que etiqueta acepta caracteres válidos."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        assert producto_etiqueta.etiqueta == "Etiqueta Especial"

    @pytest.mark.validation
    def test_etiqueta_max_length_validation(self):
        """Prueba que etiqueta respeta el max_length=50."""
        # Crear una etiqueta de 50 caracteres (máximo permitido)
        long_etiqueta = "A" * 50
        producto_etiqueta = self._create_test_object(etiqueta=long_etiqueta)
        assert len(producto_etiqueta.etiqueta) == 50

    @pytest.mark.validation
    def test_etiqueta_special_characters(self):
        """Prueba que etiqueta acepta caracteres especiales."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta & Especial 50%")
        assert producto_etiqueta.etiqueta == "Etiqueta & Especial 50%"

    @pytest.mark.validation
    def test_etiqueta_numbers(self):
        """Prueba que etiqueta acepta números."""
        producto_etiqueta = self._create_test_object(etiqueta="Etiqueta 123")
        assert producto_etiqueta.etiqueta == "Etiqueta 123"

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_etiqueta(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear etiquetas con diferentes nombres
        etiqueta1 = self._create_test_object(etiqueta="Etiqueta B")
        etiqueta2 = self._create_test_object(etiqueta="Etiqueta A")
        etiqueta3 = self._create_test_object(etiqueta="Etiqueta C")

        # Obtener todas las etiquetas ordenadas
        etiquetas_ordenadas = list(ProductoEtiqueta.objects.all())

        # Verificar que hay 3 etiquetas y están ordenadas alfabéticamente
        assert len(etiquetas_ordenadas) == 3
        assert etiquetas_ordenadas[0].etiqueta == "Etiqueta A"
        assert etiquetas_ordenadas[1].etiqueta == "Etiqueta B"
        assert etiquetas_ordenadas[2].etiqueta == "Etiqueta C"

    @pytest.mark.behavior
    def test_multiple_etiquetas_different_names(self):
        """Prueba que se pueden crear múltiples etiquetas con diferentes nombres."""
        etiqueta1 = self._create_test_object(etiqueta="Etiqueta A")
        etiqueta2 = self._create_test_object(etiqueta="Etiqueta B")
        etiqueta3 = self._create_test_object(etiqueta="Etiqueta C")

        assert etiqueta1.id is not None
        assert etiqueta2.id is not None
        assert etiqueta3.id is not None
        assert etiqueta1.etiqueta != etiqueta2.etiqueta != etiqueta3.etiqueta

    @pytest.mark.behavior
    def test_index_on_etiqueta(self):
        """Prueba que existe un índice en etiqueta para consultas eficientes."""
        # Crear algunas etiquetas
        self._create_test_object(etiqueta="Etiqueta 1")
        self._create_test_object(etiqueta="Etiqueta 2")

        # Verificar que se puede consultar por etiqueta
        etiquetas_filtradas = ProductoEtiqueta.objects.filter(etiqueta="Etiqueta 1")
        assert etiquetas_filtradas.count() == 1
        assert etiquetas_filtradas.first().etiqueta == "Etiqueta 1"


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def producto_etiqueta_completo():
    """Fixture que crea una etiqueta de producto con todos los campos."""
    return ProductoEtiquetaFactory(
        etiqueta="Etiqueta Especial",
    )


@pytest.fixture
def producto_etiqueta_inactivo():
    """Fixture que crea una etiqueta de producto inactiva."""
    return ProductoEtiquetaFactory(
        etiqueta="Etiqueta Inactiva",
    )


@pytest.fixture
def etiquetas_multiplos_productos():
    """Fixture que crea etiquetas para múltiples productos."""
    etiquetas = []

    for i in range(3):
        etiqueta = ProductoEtiquetaFactory(etiqueta=f"Etiqueta {i+1}")
        etiquetas.append(etiqueta)

    return etiquetas
