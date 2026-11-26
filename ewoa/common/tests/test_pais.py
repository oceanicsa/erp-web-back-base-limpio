"""
Pruebas unitarias para el modelo Pais.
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
from ewoa.common.models.pais import Pais
from ewoa.common.tests.factories import PaisFactory


@pytest.mark.django_db
class TestPais(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo Pais."""

    # Configuración para ModelTestMixin
    model_class = Pais
    expected_verbose_name = "país"
    expected_verbose_name_plural = "paises"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return PaisFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        PaisFactory(descripcion="País Único")

        with pytest.raises(IntegrityError):
            PaisFactory(descripcion="País Único")

    @pytest.mark.field
    def test_codigo_dane_optional(self):
        """Prueba que codigo_dane es opcional."""
        pais = PaisFactory(codigo_dane=None)
        assert pais.codigo_dane is None

    @pytest.mark.field
    def test_codigo_dane_blank_allowed(self):
        """Prueba que codigo_dane puede estar en blanco."""
        pais = PaisFactory(codigo_dane="")
        assert pais.codigo_dane == ""

    @pytest.mark.field
    def test_codigo_dane_max_length(self):
        """Prueba que codigo_dane respeta max_length."""
        max_length = Pais._meta.get_field("codigo_dane").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            pais = Pais(descripcion="Test", codigo_dane=long_codigo)
            pais.full_clean()

    @pytest.mark.field
    def test_codigo_dane_max_length_valid(self):
        """Prueba que codigo_dane acepta longitud máxima válida."""
        max_length = Pais._meta.get_field("codigo_dane").max_length
        valid_codigo = "x" * max_length
        pais = Pais(descripcion="Test", codigo_dane=valid_codigo)
        pais.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_codigo_iso_optional(self):
        """Prueba que codigo_iso es opcional."""
        pais = PaisFactory(codigo_iso=None)
        assert pais.codigo_iso is None

    @pytest.mark.field
    def test_codigo_iso_blank_allowed(self):
        """Prueba que codigo_iso puede estar en blanco."""
        pais = PaisFactory(codigo_iso="")
        assert pais.codigo_iso == ""

    @pytest.mark.field
    def test_codigo_iso_max_length(self):
        """Prueba que codigo_iso respeta max_length."""
        max_length = Pais._meta.get_field("codigo_iso").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            pais = Pais(descripcion="Test", codigo_iso=long_codigo)
            pais.full_clean()

    @pytest.mark.field
    def test_codigo_iso_max_length_valid(self):
        """Prueba que codigo_iso acepta longitud máxima válida."""
        max_length = Pais._meta.get_field("codigo_iso").max_length
        valid_codigo = "x" * max_length
        pais = Pais(descripcion="Test", codigo_iso=valid_codigo)
        pais.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_optional(self):
        """Prueba que faclatam_id es opcional."""
        pais = PaisFactory(faclatam_id=None)
        assert pais.faclatam_id is None

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id tiene validador de valor mínimo."""
        with pytest.raises(ValidationError):
            pais = Pais(descripcion="Test", faclatam_id=0)
            pais.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id acepta valor mínimo válido."""
        pais = Pais(descripcion="Test", faclatam_id=1)
        pais.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id acepta valores positivos."""
        pais = PaisFactory(faclatam_id=100)
        assert pais.faclatam_id == 100

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pais = PaisFactory(descripcion="Mi País")
        assert str(pais) == "Mi País"

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pais = PaisFactory(descripcion="Mi País")
        expected_repr = "Pais(descripcion=Mi País)"
        assert repr(pais) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pais = PaisFactory(descripcion="Mi País")
        assert pais.display_name == "Mi País"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert Pais._meta.app_label == "common"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert Pais._meta.db_table == "ttp_pais"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Pais._meta.verbose_name == "país"
        assert Pais._meta.verbose_name_plural == "paises"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = Pais._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de descripcion
        descripcion_index = indexes[0]
        assert descripcion_index.fields == ["descripcion"]


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pais():
    """Fixture para crear un país de prueba."""
    return PaisFactory()


@pytest.fixture
def multiple_paises():
    """Fixture para crear múltiples países."""
    return PaisFactory.create_batch(5)
