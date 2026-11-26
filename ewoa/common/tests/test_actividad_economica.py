"""
Pruebas unitarias para el modelo ActividadEconomica.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.tests.factories import ActividadEconomicaFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestActividadEconomica(
    CodigoFieldMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ModelMetaMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo ActividadEconomica."""

    model_class = ActividadEconomica
    expected_verbose_name = "actividad económica"
    expected_verbose_name_plural = "actividades económicas"
    expected_ordering = ["codigo"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return ActividadEconomicaFactory(**kwargs)

    # Sobrescribir métodos de mixins que necesitan el formato correcto
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion."""
        obj = ActividadEconomicaFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_str = f"{obj.codigo} - Test Descripción"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name."""
        obj = ActividadEconomicaFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_display = f"{obj.codigo} - Test Descripción"
        assert obj.display_name == expected_display

    @pytest.fixture
    def actividad_economica(self):
        """Fixture para crear una actividad económica de prueba."""
        return ActividadEconomicaFactory()

    @pytest.mark.method
    def test_str_representation(self, actividad_economica):
        """Prueba la representación string del modelo."""
        expected_str = (
            f"{actividad_economica.codigo} - {actividad_economica.descripcion}"
        )
        assert str(actividad_economica) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, actividad_economica):
        """Prueba la representación repr del modelo."""
        expected_repr = f"<ActividadEconomica(id={actividad_economica.id}, codigo={actividad_economica.codigo}, descripcion={actividad_economica.descripcion})>"
        assert repr(actividad_economica) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, actividad_economica):
        """Prueba la propiedad display_name."""
        expected_display = (
            f"{actividad_economica.codigo} - {actividad_economica.descripcion}"
        )
        assert actividad_economica.display_name == expected_display

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert ActividadEconomica._meta.app_label == "common"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert ActividadEconomica._meta.ordering == ["codigo"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert ActividadEconomica._meta.verbose_name == "actividad económica"
        assert ActividadEconomica._meta.verbose_name_plural == "actividades económicas"

    @pytest.mark.field
    def test_codigo_required(self):
        """Prueba que codigo es requerido."""
        with pytest.raises(ValidationError):
            obj = ActividadEconomica()
            obj.full_clean()

    @pytest.mark.field
    def test_codigo_unique(self):
        """Prueba que codigo es único."""
        ActividadEconomicaFactory(codigo="AE001")
        with pytest.raises(IntegrityError):
            ActividadEconomicaFactory(codigo="AE001")

    @pytest.mark.field
    def test_codigo_str_representation(self):
        """Prueba representación string con codigo."""
        obj = ActividadEconomicaFactory(codigo="AE001", descripcion="Test")
        assert str(obj) == "AE001 - Test"

    @pytest.mark.field
    def test_descripcion_required(self):
        """Prueba que descripcion es requerido."""
        with pytest.raises(ValidationError):
            obj = ActividadEconomica()
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_blank_false(self):
        """Prueba que descripcion no puede estar en blanco."""
        with pytest.raises(ValidationError):
            obj = ActividadEconomica(codigo="AE001", descripcion="")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_null_false(self):
        """Prueba que descripcion no puede ser null."""
        with pytest.raises(IntegrityError):
            ActividadEconomica.objects.create(codigo="AE001", descripcion=None)

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba la longitud máxima de descripcion."""
        max_length = ActividadEconomica._meta.get_field("descripcion").max_length
        long_descripcion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = ActividadEconomica(codigo="AE001", descripcion=long_descripcion)
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length_valid(self):
        """Prueba que descripcion con longitud máxima es válida."""
        max_length = ActividadEconomica._meta.get_field("descripcion").max_length
        valid_descripcion = "x" * max_length

        obj = ActividadEconomica(codigo="AE001", descripcion=valid_descripcion)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.descripcion == valid_descripcion
