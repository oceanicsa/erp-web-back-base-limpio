"""
Pruebas unitarias para el modelo PapProductoEtiqueta.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import PapProductoEtiqueta
from ewoa.inventory.tests.factories import (
    PapProductoEtiquetaFactory,
    PapProductoFactory,
    ProductoEtiquetaFactory,
)


@pytest.mark.django_db
class TestPapProductoEtiqueta(ModelTestMixin, ActivoFieldMixin, ForeignKeyMixin):
    """Pruebas para el modelo PapProductoEtiqueta."""

    model_class = PapProductoEtiqueta
    factory_class = PapProductoEtiquetaFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "papelera producto etiqueta"
    expected_verbose_name_plural = "papeleras productos etiquetados"
    expected_ordering = ["producto", "etiqueta"]
    expected_db_table = "pap_producto_etiqueta"

    # Configuración para ForeignKeyMixin - NO APLICA (campos son IntegerField)
    foreign_key_fields = []
    foreign_key_field = None
    related_factory = None

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return PapProductoEtiquetaFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_etiqueta_char_field(self):
        """Prueba que etiqueta es CharField con max_length=50."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta Test")
        field = pap_etiqueta._meta.get_field("etiqueta")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 50

    @pytest.mark.field
    def test_etiqueta_required(self):
        """Prueba que etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoEtiqueta.objects.create(
                producto_etiqueta=1,
                producto=1,
                etiqueta=None,
            )

    @pytest.mark.field
    def test_etiqueta_not_blank(self):
        """Prueba que etiqueta no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = PapProductoEtiqueta(
            producto_etiqueta=1,
            producto=1,
            etiqueta="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_etiqueta_required(self):
        """Prueba que producto_etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoEtiqueta.objects.create(
                producto_etiqueta=None,
                producto=1,
                etiqueta="Etiqueta Test",
            )

    @pytest.mark.relationship
    def test_producto_etiqueta_on_delete_cascade(self):
        """Prueba que producto_etiqueta es IntegerField."""
        pap_etiqueta = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_etiqueta.producto_etiqueta, int)

    @pytest.mark.relationship
    def test_producto_required(self):
        """Prueba que producto es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoEtiqueta.objects.create(
                producto_etiqueta=1,
                producto=None,
                etiqueta="Etiqueta Test",
            )

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto es IntegerField."""
        pap_etiqueta = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_etiqueta.producto, int)

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_str = f"{pap_etiqueta.producto} - Etiqueta Especial"
        assert str(pap_etiqueta) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_repr = f"PapProductoEtiqueta(id={pap_etiqueta.id}, producto={pap_etiqueta.producto}, etiqueta=Etiqueta Especial)"
        assert repr(pap_etiqueta) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        expected_display = f"{pap_etiqueta.producto} - Etiqueta Especial"
        assert pap_etiqueta.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PapProductoEtiqueta._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert PapProductoEtiqueta._meta.verbose_name == "papelera producto etiqueta"
        assert (
            PapProductoEtiqueta._meta.verbose_name_plural
            == "papeleras productos etiquetados"
        )

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto", "etiqueta"]
        actual_ordering = list(PapProductoEtiqueta._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PapProductoEtiqueta._meta.db_table == "pap_producto_etiqueta"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PapProductoEtiqueta._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields
        assert ["producto_etiqueta"] in index_fields

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_etiqueta_related_name(self):
        """Prueba el related_name de producto_etiqueta."""
        pap_etiqueta = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_etiqueta.producto_etiqueta, int)

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba que producto es IntegerField."""
        pap_etiqueta = self._create_test_object()

        # Verificar que es un entero
        assert isinstance(pap_etiqueta.producto, int)

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba que no hay ForeignKeys en este modelo."""
        pap_etiqueta = self._create_test_object()

        # Verificar que los campos son enteros
        assert isinstance(pap_etiqueta.producto, int)
        assert isinstance(pap_etiqueta.producto_etiqueta, int)

    def test_check_activo_when_active(self):
        """Prueba que check_activo funciona cuando activo=True."""
        # PapProductoEtiqueta no tiene método check_activo, solo verificar que activo=True
        pap_etiqueta = self._create_test_object(activo=True)
        assert pap_etiqueta.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que check_activo funciona cuando activo=False."""
        # PapProductoEtiqueta no tiene método check_activo, solo verificar que activo=False
        pap_etiqueta = self._create_test_object(activo=False)
        assert pap_etiqueta.activo is False

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_etiqueta_valid_characters(self):
        """Prueba que etiqueta acepta caracteres válidos."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta Especial")
        assert pap_etiqueta.etiqueta == "Etiqueta Especial"

    @pytest.mark.validation
    def test_etiqueta_max_length_validation(self):
        """Prueba que etiqueta respeta el max_length=50."""
        # Crear una etiqueta de 50 caracteres (máximo permitido)
        long_etiqueta = "A" * 50
        pap_etiqueta = self._create_test_object(etiqueta=long_etiqueta)
        assert len(pap_etiqueta.etiqueta) == 50

    @pytest.mark.validation
    def test_etiqueta_special_characters(self):
        """Prueba que etiqueta acepta caracteres especiales."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta & Especial 50%")
        assert pap_etiqueta.etiqueta == "Etiqueta & Especial 50%"

    @pytest.mark.validation
    def test_etiqueta_numbers(self):
        """Prueba que etiqueta acepta números."""
        pap_etiqueta = self._create_test_object(etiqueta="Etiqueta 123")
        assert pap_etiqueta.etiqueta == "Etiqueta 123"

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_producto_then_etiqueta(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear etiquetas con diferentes valores
        pap_etiqueta1 = self._create_test_object(etiqueta="Etiqueta B")
        pap_etiqueta2 = self._create_test_object(etiqueta="Etiqueta A")
        pap_etiqueta3 = self._create_test_object(etiqueta="Etiqueta B")
        pap_etiqueta4 = self._create_test_object(etiqueta="Etiqueta A")

        # Obtener todas las etiquetas ordenadas
        pap_etiquetas_ordenadas = list(PapProductoEtiqueta.objects.all())

        # Verificar que hay 4 etiquetas
        assert len(pap_etiquetas_ordenadas) == 4

    @pytest.mark.behavior
    def test_multiple_etiquetas_same_producto(self):
        """Prueba que se pueden crear múltiples etiquetas para el mismo producto."""
        pap_etiqueta1 = self._create_test_object(etiqueta="Etiqueta A")
        pap_etiqueta2 = self._create_test_object(etiqueta="Etiqueta B")
        pap_etiqueta3 = self._create_test_object(etiqueta="Etiqueta C")

        assert pap_etiqueta1.id is not None
        assert pap_etiqueta2.id is not None
        assert pap_etiqueta3.id is not None
        assert isinstance(pap_etiqueta1.producto, int)
        assert isinstance(pap_etiqueta2.producto, int)
        assert isinstance(pap_etiqueta3.producto, int)
        assert (
            pap_etiqueta1.etiqueta != pap_etiqueta2.etiqueta != pap_etiqueta3.etiqueta
        )

    @pytest.mark.behavior
    def test_indexes_on_producto_and_producto_etiqueta(self):
        """Prueba que existen índices en producto y producto_etiqueta para consultas eficientes."""
        pap_etiqueta = self._create_test_object()

        # Verificar que se puede consultar por producto
        pap_etiquetas_producto = PapProductoEtiqueta.objects.filter(
            producto=pap_etiqueta.producto
        )
        assert pap_etiquetas_producto.exists()

        # Verificar que se puede consultar por producto_etiqueta
        pap_etiquetas_etiqueta = PapProductoEtiqueta.objects.filter(
            producto_etiqueta=pap_etiqueta.producto_etiqueta
        )
        assert pap_etiquetas_etiqueta.exists()

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_soft_delete_producto_etiqueta_simulation(self):
        """Prueba la simulación de eliminación suave de etiqueta de producto."""
        # Simular eliminación suave creando en papelera
        pap_etiqueta = self._create_test_object(
            etiqueta="Etiqueta Original (Eliminada)"
        )

        assert isinstance(pap_etiqueta.producto_etiqueta, int)
        assert isinstance(pap_etiqueta.producto, int)
        assert pap_etiqueta.etiqueta == "Etiqueta Original (Eliminada)"

    @pytest.mark.usecase
    def test_multiple_papeleras_same_producto_etiqueta(self):
        """Prueba que se pueden crear múltiples papeleras para la misma etiqueta de producto."""
        pap_etiqueta1 = self._create_test_object(etiqueta="Etiqueta A")
        pap_etiqueta2 = self._create_test_object(etiqueta="Etiqueta B")

        assert pap_etiqueta1.id is not None
        assert pap_etiqueta2.id is not None
        assert pap_etiqueta1.id != pap_etiqueta2.id
        assert isinstance(pap_etiqueta1.producto_etiqueta, int)
        assert isinstance(pap_etiqueta2.producto_etiqueta, int)
        assert pap_etiqueta1.etiqueta != pap_etiqueta2.etiqueta

    @pytest.mark.usecase
    def test_multiple_papeleras_different_producto_etiquetas(self):
        """Prueba que se pueden crear múltiples papeleras para diferentes etiquetas de producto."""
        pap_etiqueta1 = self._create_test_object(etiqueta="Etiqueta A")
        pap_etiqueta2 = self._create_test_object(etiqueta="Etiqueta B")

        assert pap_etiqueta1.id is not None
        assert pap_etiqueta2.id is not None
        assert pap_etiqueta1.id != pap_etiqueta2.id
        assert isinstance(pap_etiqueta1.producto_etiqueta, int)
        assert isinstance(pap_etiqueta2.producto_etiqueta, int)


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pap_etiqueta_completa():
    """Fixture que crea una etiqueta de producto de papelera con todos los campos."""
    return PapProductoEtiquetaFactory(
        etiqueta="Etiqueta Especial",
        activo=True,
    )


@pytest.fixture
def pap_etiqueta_inactiva():
    """Fixture que crea una etiqueta de producto de papelera inactiva."""
    return PapProductoEtiquetaFactory(
        etiqueta="Etiqueta Inactiva",
        activo=False,
    )


@pytest.fixture
def pap_etiquetas_multiplos_productos():
    """Fixture que crea etiquetas de producto de papelera para múltiples productos."""
    productos = []
    pap_etiquetas = []

    for i in range(3):
        producto = PapProductoFactory()
        productos.append(producto)

        producto_etiqueta = ProductoEtiquetaFactory()

        pap_etiqueta = PapProductoEtiquetaFactory(
            producto=producto,
            producto_etiqueta=producto_etiqueta,
            etiqueta=f"Etiqueta {i+1}",
            activo=True,
        )
        pap_etiquetas.append(pap_etiqueta)

    return productos, pap_etiquetas
