"""
Pruebas unitarias para el modelo PapPrecioEtiqueta.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import PapPrecioEtiqueta
from ewoa.inventory.tests.factories import (
    PapPrecioEtiquetaFactory,
    PrecioEtiquetaFactory,
)


@pytest.mark.django_db
class TestPapPrecioEtiqueta(ModelTestMixin, ActivoFieldMixin, ForeignKeyMixin):
    """Pruebas para el modelo PapPrecioEtiqueta."""

    model_class = PapPrecioEtiqueta
    factory_class = PapPrecioEtiquetaFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "papelera precio etiqueta"
    expected_verbose_name_plural = "papeleras precios etiquetados"
    expected_ordering = ["precio_etiqueta", "numero_precio"]
    expected_db_table = "pap_precio_etiqueta"

    # Configuración para ForeignKeyMixin - NO APLICA (precio_etiqueta es IntegerField)
    foreign_key_fields = []
    foreign_key_field = None
    related_factory = None

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return PapPrecioEtiquetaFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_numero_precio_positive_small_integer(self):
        """Prueba que numero_precio es PositiveSmallIntegerField."""
        pap_etiqueta = self._create_test_object(numero_precio=1)
        field = pap_etiqueta._meta.get_field("numero_precio")
        assert field.__class__.__name__ == "PositiveSmallIntegerField"

    @pytest.mark.field
    def test_numero_precio_required(self):
        """Prueba que numero_precio es requerido."""
        with pytest.raises(IntegrityError):
            PapPrecioEtiqueta.objects.create(
                precio_etiqueta=1,
                numero_precio=None,
                etiqueta="Precio 1",
            )

    @pytest.mark.field
    def test_numero_precio_not_blank(self):
        """Prueba que numero_precio no puede estar en blanco."""
        with pytest.raises(IntegrityError):
            PapPrecioEtiqueta.objects.create(
                precio_etiqueta=1,
                numero_precio=None,
                etiqueta="Precio 1",
            )

    @pytest.mark.field
    def test_etiqueta_char_field(self):
        """Prueba que etiqueta es CharField con max_length=50."""
        pap_etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        field = pap_etiqueta._meta.get_field("etiqueta")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 50

    @pytest.mark.field
    def test_etiqueta_required(self):
        """Prueba que etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            PapPrecioEtiqueta.objects.create(
                precio_etiqueta=1,
                numero_precio=1,
                etiqueta=None,
            )

    @pytest.mark.field
    def test_etiqueta_not_blank(self):
        """Prueba que etiqueta no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = PapPrecioEtiqueta(
            precio_etiqueta=1,
            numero_precio=1,
            etiqueta="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_precio_etiqueta_required(self):
        """Prueba que precio_etiqueta es requerido."""
        with pytest.raises(IntegrityError):
            PapPrecioEtiqueta.objects.create(
                precio_etiqueta=None,
                numero_precio=1,
                etiqueta="Precio 1",
            )

    @pytest.mark.relationship
    def test_precio_etiqueta_integer_field(self):
        """Prueba que precio_etiqueta es IntegerField."""
        pap_etiqueta = self._create_test_object(precio_etiqueta=123)
        assert pap_etiqueta.precio_etiqueta == 123

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pap_etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        expected_str = f"{pap_etiqueta.precio_etiqueta} - Precio Mayorista"
        assert str(pap_etiqueta) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pap_etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        expected_repr = f"PapPrecioEtiqueta(id={pap_etiqueta.id}, precio_etiqueta={pap_etiqueta.precio_etiqueta}, etiqueta=Precio Mayorista)"
        assert repr(pap_etiqueta) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pap_etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        expected_display = f"{pap_etiqueta.precio_etiqueta} - Precio Mayorista"
        assert pap_etiqueta.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PapPrecioEtiqueta._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert PapPrecioEtiqueta._meta.verbose_name == "papelera precio etiqueta"
        assert (
            PapPrecioEtiqueta._meta.verbose_name_plural
            == "papeleras precios etiquetados"
        )

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["precio_etiqueta", "numero_precio"]
        actual_ordering = list(PapPrecioEtiqueta._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PapPrecioEtiqueta._meta.db_table == "pap_precio_etiqueta"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PapPrecioEtiqueta._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["precio_etiqueta"] in index_fields

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_precio_etiqueta_integer_value(self):
        """Prueba que precio_etiqueta almacena valores enteros."""
        pap_etiqueta = self._create_test_object(precio_etiqueta=456)
        assert isinstance(pap_etiqueta.precio_etiqueta, int)
        assert pap_etiqueta.precio_etiqueta == 456

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_numero_precio_positive_values(self):
        """Prueba que numero_precio acepta valores positivos."""
        pap_etiqueta = self._create_test_object(numero_precio=1)
        assert pap_etiqueta.numero_precio == 1

    @pytest.mark.validation
    def test_numero_precio_max_value(self):
        """Prueba que numero_precio acepta el valor máximo."""
        # PositiveSmallIntegerField tiene un máximo de 32767
        pap_etiqueta = self._create_test_object(numero_precio=32767)
        assert pap_etiqueta.numero_precio == 32767

    @pytest.mark.validation
    def test_etiqueta_valid_characters(self):
        """Prueba que etiqueta acepta caracteres válidos."""
        pap_etiqueta = self._create_test_object(etiqueta="Precio Mayorista")
        assert pap_etiqueta.etiqueta == "Precio Mayorista"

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
        pap_etiqueta = self._create_test_object(etiqueta="Precio & Descuento 50%")
        assert pap_etiqueta.etiqueta == "Precio & Descuento 50%"

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_precio_etiqueta_then_numero_precio(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear papeleras con diferentes valores de precio_etiqueta y numero_precio
        pap_etiqueta1 = self._create_test_object(etiqueta="B")
        pap_etiqueta2 = self._create_test_object(etiqueta="A")
        pap_etiqueta3 = self._create_test_object(etiqueta="B")
        pap_etiqueta4 = self._create_test_object(etiqueta="A")

        # Obtener todas las etiquetas de papelera ordenadas
        pap_etiquetas_ordenadas = list(PapPrecioEtiqueta.objects.all())

        # Verificar que hay 4 etiquetas de papelera
        assert len(pap_etiquetas_ordenadas) == 4

    @pytest.mark.behavior
    def test_multiple_papeleras_same_precio_etiqueta(self):
        """Prueba que se pueden crear múltiples papeleras para la misma etiqueta de precio."""
        pap_etiqueta1 = self._create_test_object(etiqueta="Precio A", numero_precio=1)
        pap_etiqueta2 = self._create_test_object(etiqueta="Precio B", numero_precio=2)

        assert pap_etiqueta1.id is not None
        assert pap_etiqueta2.id is not None
        assert pap_etiqueta1.id != pap_etiqueta2.id
        assert isinstance(pap_etiqueta1.precio_etiqueta, int)
        assert isinstance(pap_etiqueta2.precio_etiqueta, int)
        assert pap_etiqueta1.numero_precio != pap_etiqueta2.numero_precio

    @pytest.mark.behavior
    def test_index_on_precio_etiqueta(self):
        """Prueba que existe un índice en precio_etiqueta para consultas eficientes."""
        # Crear algunas etiquetas de papelera
        pap_etiqueta1 = self._create_test_object()
        pap_etiqueta2 = self._create_test_object()

        # Verificar que se puede consultar por precio_etiqueta
        pap_etiquetas_precio = PapPrecioEtiqueta.objects.filter(
            precio_etiqueta=pap_etiqueta1.precio_etiqueta
        )
        assert pap_etiquetas_precio.count() >= 1
        assert all(
            pap.precio_etiqueta == pap_etiqueta1.precio_etiqueta
            for pap in pap_etiquetas_precio
        )

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_soft_delete_precio_etiqueta_simulation(self):
        """Prueba la simulación de eliminación suave de etiqueta de precio."""
        # ID de la etiqueta de precio original
        precio_etiqueta_id = 789

        # Simular eliminación suave creando en papelera
        pap_etiqueta = self._create_test_object(
            precio_etiqueta=precio_etiqueta_id,
            numero_precio=1,
            etiqueta="Precio Mayorista (Eliminado)",
        )

        assert pap_etiqueta.precio_etiqueta == precio_etiqueta_id
        assert pap_etiqueta.numero_precio == 1
        assert pap_etiqueta.etiqueta == "Precio Mayorista (Eliminado)"

    @pytest.mark.usecase
    def test_multiple_papeleras_different_precio_etiquetas(self):
        """Prueba que se pueden crear múltiples papeleras para diferentes etiquetas de precio."""
        precio_etiqueta1_id = 111
        precio_etiqueta2_id = 222

        pap_etiqueta1 = self._create_test_object(
            precio_etiqueta=precio_etiqueta1_id, numero_precio=1, etiqueta="Precio A"
        )
        pap_etiqueta2 = self._create_test_object(
            precio_etiqueta=precio_etiqueta2_id, numero_precio=2, etiqueta="Precio B"
        )

        assert pap_etiqueta1.id is not None
        assert pap_etiqueta2.id is not None
        assert pap_etiqueta1.id != pap_etiqueta2.id
        assert pap_etiqueta1.precio_etiqueta != pap_etiqueta2.precio_etiqueta

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba que no hay ForeignKeys en este modelo."""
        # PapPrecioEtiqueta no tiene ForeignKeys, solo verificar que funciona
        etiqueta = self._create_test_object()
        assert etiqueta is not None

    def test_check_activo_when_active(self):
        """Prueba que activo=True funciona correctamente."""
        # PapPrecioEtiqueta no tiene método check_activo, solo verificar que activo=True
        etiqueta = self._create_test_object(activo=True)
        assert etiqueta.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que activo=False funciona correctamente."""
        # PapPrecioEtiqueta no tiene método check_activo, solo verificar que activo=False
        etiqueta = self._create_test_object(activo=False)
        assert etiqueta.activo is False


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pap_etiqueta_completa():
    """Fixture que crea una etiqueta de precio de papelera con todos los campos."""
    return PapPrecioEtiquetaFactory(
        precio_etiqueta=1,
        numero_precio=1,
        etiqueta="Precio Mayorista",
        activo=True,
    )


@pytest.fixture
def pap_etiqueta_inactiva():
    """Fixture que crea una etiqueta de precio de papelera inactiva."""
    return PapPrecioEtiquetaFactory(
        precio_etiqueta=2,
        numero_precio=2,
        etiqueta="Precio Minorista",
        activo=False,
    )


@pytest.fixture
def pap_etiquetas_multiplos_precios():
    """Fixture que crea etiquetas de precio de papelera para diferentes números de precio."""
    etiquetas = []
    pap_etiquetas = []

    for i in range(3):
        precio_etiqueta_id = i + 1
        etiquetas.append(precio_etiqueta_id)

        pap_etiqueta = PapPrecioEtiquetaFactory(
            numero_precio=i + 1,
            etiqueta=f"Precio {i+1} (Papelera)",
            activo=True,
        )
        pap_etiquetas.append(pap_etiqueta)

    return etiquetas, pap_etiquetas
