"""
Pruebas unitarias para el modelo Regimen.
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
from ewoa.common.models.regimen import Regimen
from ewoa.common.tests.factories import RegimenFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestRegimen(
    DescripcionFieldMixin, TimestampsMixin, ModelMetaMixin, ActivoFieldMixin
):
    """Pruebas para el modelo Regimen."""

    model_class = Regimen
    expected_verbose_name = "regimen"
    expected_verbose_name_plural = "regimenes"
    expected_ordering = ["descripcion"]  # No tiene ordering definido

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return RegimenFactory(**kwargs)

    @pytest.fixture
    def regimen(self):
        """Fixture para crear un régimen de prueba."""
        return RegimenFactory()

    @pytest.mark.method
    def test_str_representation(self, regimen):
        """Prueba la representación string del modelo."""
        assert str(regimen) == regimen.descripcion

    @pytest.mark.method
    def test_repr_representation(self, regimen):
        """Prueba la representación repr del modelo."""
        expected_repr = f"<Regimen(id={regimen.id}, descripcion={regimen.descripcion})>"
        assert repr(regimen) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, regimen):
        """Prueba la propiedad display_name."""
        assert regimen.display_name == str(regimen)
        assert regimen.display_name == regimen.descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert Regimen._meta.app_label == "common"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert Regimen._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Regimen._meta.verbose_name == "regimen"
        assert Regimen._meta.verbose_name_plural == "regimenes"

    @pytest.mark.field
    def test_descripcion_required(self):
        """Prueba que descripcion es requerido."""
        with pytest.raises(ValidationError):
            obj = Regimen()
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_blank_false(self):
        """Prueba que descripcion no puede estar en blanco."""
        with pytest.raises(ValidationError):
            obj = Regimen(descripcion="")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_null_false(self):
        """Prueba que descripcion no puede ser null."""
        with pytest.raises(IntegrityError):
            Regimen.objects.create(descripcion=None)

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba la longitud máxima de descripcion."""
        max_length = Regimen._meta.get_field("descripcion").max_length
        long_descripcion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = Regimen(descripcion=long_descripcion)
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length_valid(self):
        """Prueba que descripcion con longitud máxima es válida."""
        max_length = Regimen._meta.get_field("descripcion").max_length
        valid_descripcion = "x" * max_length

        obj = Regimen(descripcion=valid_descripcion)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.descripcion == valid_descripcion
