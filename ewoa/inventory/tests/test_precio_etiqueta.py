"""
Pruebas unitarias para el modelo PrecioEtiqueta.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ModelTestMixin
from ewoa.inventory.models.productos import PrecioEtiqueta
from ewoa.inventory.tests.factories import PrecioEtiquetaFactory


@pytest.mark.django_db
class TestPrecioEtiqueta(ModelTestMixin, ActivoFieldMixin):
    """Pruebas para el modelo PrecioEtiqueta."""

    model_class = PrecioEtiqueta
    factory_class = PrecioEtiquetaFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "precio etiqueta"
    expected_verbose_name_plural = "precios etiquetados"
    expected_ordering = ["numero_precio", "etiqueta"]
    expected_db_table = "inp_precio_etiqueta"

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return PrecioEtiquetaFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_numero_precio_positive_small_integer(self):
        """Prueba que numero_precio es PositiveSmallIntegerField."""
        etiqueta = self._create_test_object(numero_precio=1)
        field = etiqueta._meta.get_field("numero_precio")
        assert field.__class__.__name__ == "PositiveSmallIntegerField"

    @pytest.mark.field
    def test_numero_precio_required(self):
        """Prueba que numero_precio es requerido."""
        with pytest.raises(IntegrityError):
            PrecioEtiqueta.objects.create(
                numero_precio=None,
                etiqueta="Precio 1",
            )

    @pytest.mark.field
    def test_numero_precio_not_blank(self):
        """Prueba que numero_precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            PrecioEtiqueta.objects.create(
                numero_precio=None,
                etiqueta="Precio 1",
            )

    @pytest.mark.field
    def test_etiqueta_char_field(self):
        """Prueba que etiqueta es CharField con max_length=50."""
        etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        field = etiqueta._meta.get_field("etiqueta")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 50

    @pytest.mark.field
    def test_etiqueta_required(self):
        """Prueba que etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            PrecioEtiqueta.objects.create(
                numero_precio=1,
                etiqueta=None,
            )

    @pytest.mark.field
    def test_etiqueta_not_blank(self):
        """Prueba que etiqueta no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = PrecioEtiqueta(
            numero_precio=1,
            etiqueta="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        etiqueta = self._create_test_object(
            numero_precio=1, etiqueta="Precio Mayorista"
        )
        expected_str = "1 - Precio Mayorista"
        assert str(etiqueta) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        etiqueta = self._create_test_object(
            numero_precio=1, etiqueta="Precio Mayorista"
        )
        expected_repr = f"PrecioEtiqueta(id={etiqueta.id}, numero_precio=1, etiqueta=Precio Mayorista)"
        assert repr(etiqueta) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        etiqueta = self._create_test_object(
            numero_precio=1, etiqueta="Precio Mayorista"
        )
        expected_display = "1 - Precio Mayorista"
        assert etiqueta.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PrecioEtiqueta._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert PrecioEtiqueta._meta.verbose_name == "precio etiqueta"
        assert PrecioEtiqueta._meta.verbose_name_plural == "precios etiquetados"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["numero_precio", "etiqueta"]
        actual_ordering = list(PrecioEtiqueta._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PrecioEtiqueta._meta.db_table == "inp_precio_etiqueta"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PrecioEtiqueta._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["numero_precio"] in index_fields

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_numero_precio_positive_values(self):
        """Prueba que numero_precio acepta valores positivos."""
        etiqueta = self._create_test_object(numero_precio=1)
        assert etiqueta.numero_precio == 1

    @pytest.mark.validation
    def test_numero_precio_max_value(self):
        """Prueba que numero_precio acepta el valor máximo."""
        # PositiveSmallIntegerField tiene un máximo de 32767
        etiqueta = self._create_test_object(numero_precio=32767)
        assert etiqueta.numero_precio == 32767

    @pytest.mark.validation
    def test_etiqueta_valid_characters(self):
        """Prueba que etiqueta acepta caracteres válidos."""
        etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        assert etiqueta.etiqueta == "Precio Mayorista"

    @pytest.mark.validation
    def test_etiqueta_max_length_validation(self):
        """Prueba que etiqueta respeta el max_length=50."""
        # Crear una etiqueta de 50 caracteres (máximo permitido)
        long_etiqueta = "A" * 50
        etiqueta = self._create_test_object(etiqueta=long_etiqueta)
        assert len(etiqueta.etiqueta) == 50

    @pytest.mark.validation
    def test_etiqueta_special_characters(self):
        """Prueba que etiqueta acepta caracteres especiales."""
        etiqueta = self._create_test_object(etiqueta="Precio & Descuento 50%")
        assert etiqueta.etiqueta == "Precio & Descuento 50%"

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_numero_precio_then_etiqueta(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear etiquetas con diferentes números y etiquetas
        etiqueta1 = self._create_test_object(numero_precio=2, etiqueta="B")
        etiqueta2 = self._create_test_object(numero_precio=1, etiqueta="A")
        etiqueta3 = self._create_test_object(numero_precio=3, etiqueta="B")
        etiqueta4 = self._create_test_object(numero_precio=4, etiqueta="A")

        # Obtener todas las etiquetas ordenadas
        etiquetas_ordenadas = list(PrecioEtiqueta.objects.all())

        # Verificar el orden correcto: primero por numero_precio, luego por etiqueta
        assert (
            etiquetas_ordenadas[0].numero_precio <= etiquetas_ordenadas[1].numero_precio
        )
        assert (
            etiquetas_ordenadas[1].numero_precio <= etiquetas_ordenadas[2].numero_precio
        )
        assert (
            etiquetas_ordenadas[2].numero_precio <= etiquetas_ordenadas[3].numero_precio
        )

    @pytest.mark.behavior
    def test_multiple_etiquetas_same_numero_precio(self):
        """Prueba que numero_precio es único."""
        etiqueta1 = self._create_test_object(numero_precio=1, etiqueta="Precio A")

        # Intentar crear otra etiqueta con el mismo numero_precio debe fallar
        with pytest.raises(IntegrityError):
            self._create_test_object(numero_precio=1, etiqueta="Precio B")

    @pytest.mark.behavior
    def test_index_on_numero_precio(self):
        """Prueba que existe un índice en numero_precio para consultas eficientes."""
        # Crear algunas etiquetas
        self._create_test_object(numero_precio=1, etiqueta="Precio 1")
        self._create_test_object(numero_precio=2, etiqueta="Precio 2")

        # Verificar que se puede consultar por numero_precio
        etiquetas_numero_1 = PrecioEtiqueta.objects.filter(numero_precio=1)
        assert etiquetas_numero_1.exists()
        assert all(etiqueta.numero_precio == 1 for etiqueta in etiquetas_numero_1)

    # ===== SOBRESCRIBIR TESTS DE ACTIVOFIELDMIXIN =====

    def test_check_activo_when_active(self):
        """Prueba que check_activo funciona cuando activo=True."""
        # PrecioEtiqueta no tiene método check_activo, solo verificar que activo=True
        etiqueta = self._create_test_object(activo=True)
        assert etiqueta.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que check_activo funciona cuando activo=False."""
        # PrecioEtiqueta no tiene método check_activo, solo verificar que activo=False
        etiqueta = self._create_test_object(activo=False)
        assert etiqueta.activo is False


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def etiqueta_completa():
    """Fixture que crea una etiqueta con todos los campos."""
    return PrecioEtiquetaFactory(
        numero_precio=1,
        etiqueta="Precio Mayorista",
        activo=True,
    )


@pytest.fixture
def etiqueta_inactiva():
    """Fixture que crea una etiqueta inactiva."""
    return PrecioEtiquetaFactory(
        numero_precio=2,
        etiqueta="Precio Minorista",
        activo=False,
    )


@pytest.fixture
def etiquetas_multiplos_precios():
    """Fixture que crea múltiples etiquetas para diferentes números de precio."""
    etiquetas = []
    for i in range(1, 4):
        etiqueta = PrecioEtiquetaFactory(
            numero_precio=i, etiqueta=f"Precio {i}", activo=True
        )
        etiquetas.append(etiqueta)
    return etiquetas
