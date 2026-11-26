"""
Pruebas unitarias para el modelo Bodega.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.common.tests.factories import CentroDeCostoFactory, CiudadFactory
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
class TestBodega(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo Bodega."""

    # Configuración para ModelTestMixin
    model_class = Bodega
    expected_verbose_name = "bodega"
    expected_verbose_name_plural = "bodegas"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return BodegaFactory(**kwargs)

    # ===== SOBRESCRITURA DE MIXINS =====

    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Sobrescribir para el formato especial de Bodega."""
        obj = self._create_test_object(descripcion="Test Descripción", prefijo="BOD01")
        assert str(obj) == "Test Descripción - BOD01"

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Sobrescribir para el formato especial de Bodega."""
        obj = self._create_test_object(descripcion="Test Descripción", prefijo="BOD01")
        assert obj.display_name == "Test Descripción - BOD01"

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        BodegaFactory(descripcion="Bodega Única")

        with pytest.raises(IntegrityError):
            BodegaFactory(descripcion="Bodega Única")

    @pytest.mark.field
    def test_prefijo_required(self):
        """Prueba que prefijo es requerido."""
        with pytest.raises(ValidationError):
            bodega = Bodega(descripcion="Test Bodega")
            bodega.full_clean()

    @pytest.mark.field
    def test_prefijo_unique(self):
        """Prueba que prefijo es único."""
        BodegaFactory(prefijo="BOD01")

        with pytest.raises(IntegrityError):
            BodegaFactory(prefijo="BOD01")

    @pytest.mark.field
    def test_prefijo_max_length(self):
        """Prueba que prefijo respeta max_length."""
        max_length = Bodega._meta.get_field("prefijo").max_length
        long_prefijo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            bodega = Bodega(descripcion="Test", prefijo=long_prefijo)
            bodega.full_clean()

    @pytest.mark.field
    def test_prefijo_max_length_valid(self):
        """Prueba que prefijo acepta longitud máxima válida."""
        max_length = Bodega._meta.get_field("prefijo").max_length
        valid_prefijo = "x" * max_length
        bodega = Bodega(descripcion="Test", prefijo=valid_prefijo)
        bodega.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_centro_costo_optional(self):
        """Prueba que centro_costo es opcional."""
        bodega = BodegaFactory(centro_costo=None)
        assert bodega.centro_costo is None

    @pytest.mark.field
    def test_centro_costo_on_delete_restrict(self):
        """Prueba que centro_costo tiene on_delete=RESTRICT."""
        centro_costo = CentroDeCostoFactory()
        BodegaFactory(centro_costo=centro_costo)

        # Intentar eliminar el centro de costo debe fallar por RESTRICT
        with pytest.raises(Exception):  # ProtectedError o similar
            centro_costo.delete()

    @pytest.mark.field
    def test_ciudad_optional(self):
        """Prueba que ciudad es opcional."""
        bodega = BodegaFactory(ciudad=None)
        assert bodega.ciudad is None

    @pytest.mark.field
    def test_ciudad_on_delete_restrict(self):
        """Prueba que ciudad tiene on_delete=RESTRICT."""
        ciudad = CiudadFactory()
        BodegaFactory(ciudad=ciudad)

        # Intentar eliminar la ciudad debe fallar por RESTRICT
        with pytest.raises(Exception):  # ProtectedError o similar
            ciudad.delete()

    @pytest.mark.field
    def test_maneja_existencias_default_true(self):
        """Prueba que maneja_existencias tiene default True."""
        bodega = BodegaFactory()
        assert bodega.maneja_existencias is True

    @pytest.mark.field
    def test_maneja_existencias_can_be_false(self):
        """Prueba que maneja_existencias puede ser False."""
        bodega = BodegaFactory(maneja_existencias=False)
        assert bodega.maneja_existencias is False

    @pytest.mark.field
    def test_direccion_optional(self):
        """Prueba que direccion es opcional."""
        bodega = BodegaFactory(direccion=None)
        assert bodega.direccion is None

    @pytest.mark.field
    def test_direccion_blank_allowed(self):
        """Prueba que direccion puede estar en blanco."""
        bodega = BodegaFactory(direccion="")
        assert bodega.direccion == ""

    @pytest.mark.field
    def test_direccion_max_length(self):
        """Prueba que direccion respeta max_length."""
        max_length = Bodega._meta.get_field("direccion").max_length
        long_direccion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            bodega = Bodega(
                descripcion="Test", prefijo="BOD01", direccion=long_direccion
            )
            bodega.full_clean()

    @pytest.mark.field
    def test_direccion_max_length_valid(self):
        """Prueba que direccion acepta longitud máxima válida."""
        max_length = Bodega._meta.get_field("direccion").max_length
        valid_direccion = "x" * max_length
        bodega = Bodega(descripcion="Test", prefijo="BOD01", direccion=valid_direccion)
        bodega.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_telefono_optional(self):
        """Prueba que telefono es opcional."""
        bodega = BodegaFactory(telefono=None)
        assert bodega.telefono is None

    @pytest.mark.field
    def test_telefono_blank_allowed(self):
        """Prueba que telefono puede estar en blanco."""
        bodega = BodegaFactory(telefono="")
        assert bodega.telefono == ""

    @pytest.mark.field
    def test_telefono_max_length(self):
        """Prueba que telefono respeta max_length."""
        max_length = Bodega._meta.get_field("telefono").max_length
        long_telefono = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            bodega = Bodega(descripcion="Test", prefijo="BOD01", telefono=long_telefono)
            bodega.full_clean()

    @pytest.mark.field
    def test_telefono_max_length_valid(self):
        """Prueba que telefono acepta longitud máxima válida."""
        max_length = Bodega._meta.get_field("telefono").max_length
        valid_telefono = "x" * max_length
        bodega = Bodega(descripcion="Test", prefijo="BOD01", telefono=valid_telefono)
        bodega.full_clean()  # No debe lanzar excepción

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        bodega = BodegaFactory(descripcion="Mi Bodega", prefijo="BOD01")
        assert str(bodega) == "Mi Bodega - BOD01"

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        bodega = BodegaFactory(descripcion="Mi Bodega", prefijo="BOD01")
        expected_repr = "Bodega(descripcion=Mi Bodega, prefijo=BOD01)"
        assert repr(bodega) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        bodega = BodegaFactory(descripcion="Mi Bodega", prefijo="BOD01")
        assert bodega.display_name == "Mi Bodega - BOD01"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert Bodega._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert Bodega._meta.db_table == "inp_bodega"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Bodega._meta.verbose_name == "bodega"
        assert Bodega._meta.verbose_name_plural == "bodegas"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = Bodega._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de prefijo
        prefijo_index = indexes[0]
        assert prefijo_index.fields == ["prefijo"]


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def bodega():
    """Fixture para crear una bodega de prueba."""
    return BodegaFactory()


@pytest.fixture
def multiple_bodegas():
    """Fixture para crear múltiples bodegas."""
    return BodegaFactory.create_batch(5)


@pytest.fixture
def bodega_completa():
    """Fixture para crear una bodega con todos los campos."""
    centro_costo = CentroDeCostoFactory(descripcion="Centro Principal")
    ciudad = CiudadFactory(descripcion="Bogotá")
    return BodegaFactory(
        descripcion="Bodega Principal",
        prefijo="PRIN",
        centro_costo=centro_costo,
        ciudad=ciudad,
        direccion="Calle 123 #45-67",
        telefono="555-1234",
        maneja_existencias=True,
        activo=True,
    )


@pytest.fixture
def bodega_sin_relaciones():
    """Fixture para crear una bodega sin ForeignKeys opcionales."""
    return BodegaFactory(
        centro_costo=None,
        ciudad=None,
        direccion=None,
        telefono=None,
    )
