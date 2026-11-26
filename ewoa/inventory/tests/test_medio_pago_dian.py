"""
Pruebas unitarias para el modelo MedioPagoDian.
"""

import pytest
from django.core.exceptions import ValidationError

from ewoa.common.mixins_tests import (
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
)
from ewoa.inventory.models.forma_pago import MedioPagoDian
from ewoa.inventory.tests.factories import MedioPagoDianFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestMedioPagoDian(CodigoFieldMixin, DescripcionFieldMixin, ModelMetaMixin):
    """Pruebas para el modelo MedioPagoDian."""

    model_class = MedioPagoDian
    expected_verbose_name = "medio de pago Dian"
    expected_verbose_name_plural = "medios de pago Dian"
    expected_ordering = ["codigo"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba con faclatam_id requerido."""
        if "faclatam_id" not in kwargs:
            kwargs["faclatam_id"] = 1
        return self.model_class.objects.create(**kwargs)

    # Sobrescribir métodos de mixins que necesitan el formato correcto
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion."""
        obj = MedioPagoDianFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_str = f"{obj.codigo} - Test Descripción"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name."""
        obj = MedioPagoDianFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_display = f"{obj.codigo} - Test Descripción"
        assert obj.display_name == expected_display

    @pytest.fixture
    def medio_pago_dian(self):
        """Fixture para crear un medio de pago DIAN de prueba."""
        return MedioPagoDianFactory()

    @pytest.mark.field
    def test_faclatam_id_required(self):
        """Prueba que faclatam_id es requerido."""
        with pytest.raises(ValidationError):
            obj = MedioPagoDian(codigo="TEST", descripcion="Test")
            obj.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id no puede ser menor que 1."""
        with pytest.raises(ValidationError):
            obj = MedioPagoDian(codigo="TEST", descripcion="Test", faclatam_id=0)
            obj.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id con valor mínimo es válido."""
        obj = MedioPagoDian(codigo="TEST", descripcion="Test", faclatam_id=1)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.faclatam_id == 1

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id puede ser un valor positivo."""
        obj = MedioPagoDian(codigo="TEST2", descripcion="Test2", faclatam_id=100)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.faclatam_id == 100

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert MedioPagoDian._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert MedioPagoDian._meta.ordering == ["codigo"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert MedioPagoDian._meta.verbose_name == "medio de pago Dian"
        assert MedioPagoDian._meta.verbose_name_plural == "medios de pago Dian"

    @pytest.mark.method
    def test_str_representation(self, medio_pago_dian):
        """Prueba la representación string del modelo."""
        expected_str = f"{medio_pago_dian.codigo} - {medio_pago_dian.descripcion}"
        assert str(medio_pago_dian) == expected_str

    @pytest.mark.property
    def test_display_name_property(self, medio_pago_dian):
        """Prueba la propiedad display_name."""
        expected_display = f"{medio_pago_dian.codigo} - {medio_pago_dian.descripcion}"
        assert medio_pago_dian.display_name == expected_display

    @pytest.mark.method
    def test_obtener_columnas_exportar(self):
        """Prueba el método obtener_columnas_exportar."""
        columnas = MedioPagoDian.obtener_columnas_exportar()

        assert isinstance(columnas, list)

        columnas_keys = [col.llave for col in columnas]
        assert "codigo" in columnas_keys
        assert "descripcion" in columnas_keys

        descripcion_col = next(col for col in columnas if col.llave == "descripcion")
        assert descripcion_col.titulo == "Descripción"

    @pytest.mark.method
    def test_obtener_campos_importar(self):
        """Prueba el método obtener_campos_importar."""
        campos = MedioPagoDian.obtener_campos_importar()

        assert isinstance(campos, list)
        # codigo se auto-asigna en el importer; Excel solo pide descripción
        assert len(campos) == 1

        campo_descripcion = campos[0]
        assert campo_descripcion.llave == "descripcion"
        assert campo_descripcion.titulo == "Descripción"
        assert campo_descripcion.tipo == str
