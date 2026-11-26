"""
Pruebas unitarias para el modelo TipoTercero.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.common.models.tercero import TipoTercero
from ewoa.common.tests.factories import TipoTerceroFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestTipoTercero(
    DescripcionFieldMixin, TimestampsMixin, ModelMetaMixin, ActivoFieldMixin
):
    """Pruebas para el modelo TipoTercero."""

    model_class = TipoTercero
    expected_verbose_name = "tipo de tercero"
    expected_verbose_name_plural = "tipos de tercero"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return TipoTerceroFactory(**kwargs)

    @pytest.fixture
    def tipo_tercero(self):
        """Fixture para crear un tipo de tercero de prueba."""
        return TipoTerceroFactory()

    @pytest.mark.method
    def test_str_representation(self, tipo_tercero):
        """Prueba la representación string del modelo."""
        assert str(tipo_tercero) == tipo_tercero.descripcion

    @pytest.mark.method
    def test_repr_representation(self, tipo_tercero):
        """Prueba la representación repr del modelo."""
        expected_repr = f"TipoTercero(descripcion={tipo_tercero.descripcion})"
        assert repr(tipo_tercero) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, tipo_tercero):
        """Prueba la propiedad display_name."""
        assert tipo_tercero.display_name == str(tipo_tercero)
        assert tipo_tercero.display_name == tipo_tercero.descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert TipoTercero._meta.app_label == "common"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert TipoTercero._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert TipoTercero._meta.verbose_name == "tipo de tercero"
        assert TipoTercero._meta.verbose_name_plural == "tipos de tercero"

    @pytest.mark.field
    def test_descripcion_required(self):
        """Prueba que descripcion es requerido."""
        with pytest.raises(ValidationError):
            obj = TipoTercero()
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_blank_false(self):
        """Prueba que descripcion no puede estar en blanco."""
        with pytest.raises(ValidationError):
            obj = TipoTercero(descripcion="")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_null_false(self):
        """Prueba que descripcion no puede ser null."""
        with pytest.raises(IntegrityError):
            TipoTercero.objects.create(descripcion=None)

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba la longitud máxima de descripcion."""
        max_length = TipoTercero._meta.get_field("descripcion").max_length
        long_descripcion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = TipoTercero(descripcion=long_descripcion)
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length_valid(self):
        """Prueba que descripcion con longitud máxima es válida."""
        max_length = TipoTercero._meta.get_field("descripcion").max_length
        valid_descripcion = "x" * max_length

        obj = TipoTercero(descripcion=valid_descripcion)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.descripcion == valid_descripcion
