"""
Pruebas unitarias para el modelo Grupo.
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
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.tests.factories import GrupoFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestGrupo(
    DescripcionFieldMixin, TimestampsMixin, ModelMetaMixin, ActivoFieldMixin
):
    """Pruebas para el modelo Grupo."""

    model_class = Grupo
    expected_verbose_name = "grupo"
    expected_verbose_name_plural = "grupos"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return GrupoFactory(**kwargs)

    @pytest.fixture
    def grupo(self):
        """Fixture para crear un grupo de prueba."""
        return GrupoFactory()

    @pytest.mark.method
    def test_str_representation(self, grupo):
        """Prueba la representación string del modelo."""
        assert str(grupo) == grupo.descripcion

    @pytest.mark.method
    def test_repr_representation(self, grupo):
        """Prueba la representación repr del modelo."""
        expected_repr = f"<Grupo(id={grupo.id}, descripcion={grupo.descripcion})>"
        assert repr(grupo) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, grupo):
        """Prueba la propiedad display_name."""
        assert grupo.display_name == str(grupo)
        assert grupo.display_name == grupo.descripcion

    @pytest.mark.field
    def test_descripcion_blank_false(self):
        """Prueba que descripcion no puede estar en blanco."""
        with pytest.raises(ValidationError):
            grupo = Grupo(descripcion="")
            grupo.full_clean()

    @pytest.mark.field
    def test_descripcion_null_false(self):
        """Prueba que descripcion no puede ser null."""
        with pytest.raises(IntegrityError):
            Grupo.objects.create(descripcion=None)

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba la longitud máxima de descripcion."""
        # Obtener max_length del campo
        max_length = Grupo._meta.get_field("descripcion").max_length

        # Crear descripción que exceda el límite
        long_descripcion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            grupo = Grupo(descripcion=long_descripcion)
            grupo.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length_valid(self):
        """Prueba que descripcion con longitud máxima es válida."""
        max_length = Grupo._meta.get_field("descripcion").max_length
        valid_descripcion = "x" * max_length

        grupo = Grupo(descripcion=valid_descripcion)
        grupo.full_clean()  # No debe lanzar excepción
        grupo.save()

        assert grupo.descripcion == valid_descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert Grupo._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert Grupo._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Grupo._meta.verbose_name == "grupo"
        assert Grupo._meta.verbose_name_plural == "grupos"
