"""
Pruebas unitarias para el modelo UnidadDeMedidaDian.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
)
from ewoa.core.models.unidad_medida import UnidadDeMedidaDian
from ewoa.core.tests.factories import UnidadDeMedidaDianFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestUnidadDeMedidaDian(CodigoFieldMixin, DescripcionFieldMixin, ModelMetaMixin):
    """Pruebas para el modelo UnidadDeMedidaDian."""

    model_class = UnidadDeMedidaDian
    expected_verbose_name = "unidad de medida dian"
    expected_verbose_name_plural = (
        "unidad de medida dians"  # Django pluraliza automáticamente
    )
    expected_ordering = ["codigo"]

    # Sobrescribir métodos de mixins que necesitan faclatam_id
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion."""
        obj = UnidadDeMedidaDianFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_str = f"{obj.codigo} - Test Descripción"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name."""
        obj = UnidadDeMedidaDianFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_display = f"{obj.codigo} - Test Descripción"
        assert obj.display_name == expected_display

    @pytest.mark.field
    def test_codigo_unique(self):
        """Prueba que codigo es único."""
        UnidadDeMedidaDianFactory(codigo="TEST001")
        with pytest.raises(IntegrityError):
            UnidadDeMedidaDianFactory(codigo="TEST001")

    @pytest.mark.field
    def test_codigo_str_representation(self):
        """Prueba representación string con codigo."""
        obj = UnidadDeMedidaDianFactory(codigo="TEST001", descripcion="Test")
        assert str(obj) == "TEST001 - Test"

    @pytest.fixture
    def unidad_dian(self):
        """Fixture para crear una unidad de medida DIAN de prueba."""
        return UnidadDeMedidaDianFactory()

    @pytest.mark.field
    def test_faclatam_id_required(self):
        """Prueba que faclatam_id es requerido."""
        with pytest.raises(ValidationError):
            obj = UnidadDeMedidaDian(codigo="TEST", descripcion="Test")
            obj.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id debe ser mayor a 0."""
        with pytest.raises(ValidationError):
            obj = UnidadDeMedidaDian(codigo="TEST", descripcion="Test", faclatam_id=0)
            obj.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id con valor mínimo válido es correcto."""
        obj = UnidadDeMedidaDian(codigo="TEST", descripcion="Test", faclatam_id=1)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.faclatam_id == 1

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id acepta valores positivos."""
        obj = UnidadDeMedidaDian(codigo="TEST", descripcion="Test", faclatam_id=100)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.faclatam_id == 100

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert UnidadDeMedidaDian._meta.app_label == "core"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert UnidadDeMedidaDian._meta.ordering == ["codigo"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert UnidadDeMedidaDian._meta.verbose_name == "unidad de medida dian"
        # Django pluraliza automáticamente, por eso es "unidad de medida dians"
        assert UnidadDeMedidaDian._meta.verbose_name_plural == "unidad de medida dians"

    @pytest.mark.method
    def test_str_representation(self, unidad_dian):
        """Prueba la representación string del modelo."""
        expected_str = f"{unidad_dian.codigo} - {unidad_dian.descripcion}"
        assert str(unidad_dian) == expected_str

    @pytest.mark.property
    def test_display_name_property(self, unidad_dian):
        """Prueba la propiedad display_name."""
        assert unidad_dian.display_name == str(unidad_dian)
        expected_display = f"{unidad_dian.codigo} - {unidad_dian.descripcion}"
        assert unidad_dian.display_name == expected_display

    @pytest.mark.method
    def test_obtener_campos_importar(self):
        """Prueba el método obtener_campos_importar."""
        campos = UnidadDeMedidaDian.obtener_campos_importar()

        assert isinstance(campos, list)
        # codigo se auto-asigna en el importer; Excel solo pide descripción
        assert len(campos) == 1

        campo_descripcion = campos[0]
        assert campo_descripcion.llave == "descripcion"
        assert campo_descripcion.titulo == "Descripción"
        assert campo_descripcion.tipo == str
