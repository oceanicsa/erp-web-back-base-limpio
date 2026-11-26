"""
Pruebas unitarias para el modelo UnidadDeMedida.
"""

import pytest

from ewoa.common.mixins_tests import (
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ForeignKeyMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.tests.factories import UnidadDeMedidaDianFactory, UnidadDeMedidaFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestUnidadDeMedida(
    CodigoFieldMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    ModelMetaMixin,
):
    """Pruebas para el modelo UnidadDeMedida."""

    model_class = UnidadDeMedida
    expected_verbose_name = "unidad de medida"
    expected_verbose_name_plural = "unidades de medida"
    expected_ordering = ["descripcion"]

    # Para ForeignKeyMixin
    related_factory = UnidadDeMedidaDianFactory
    foreign_key_field = "dian_unidad"
    related_name = "unidades_de_medida"

    # Sobrescribir métodos de mixins que necesitan el formato correcto
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion."""
        obj = UnidadDeMedidaFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_str = f"{obj.codigo} - Test Descripción"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name."""
        obj = UnidadDeMedidaFactory(descripcion="Test Descripción")
        # El modelo hereda de CodigoDescripcionModel que tiene formato "codigo - descripcion"
        expected_display = f"{obj.codigo} - Test Descripción"
        assert obj.display_name == expected_display

    @pytest.fixture
    def unidad_dian(self):
        """Fixture para crear una unidad de medida DIAN de prueba."""
        return UnidadDeMedidaDianFactory()

    @pytest.fixture
    def unidad_medida(self, unidad_dian):
        """Fixture para crear una unidad de medida de prueba."""
        return UnidadDeMedidaFactory(dian_unidad=unidad_dian)

    @pytest.mark.method
    def test_str_representation(self, unidad_medida):
        """Prueba la representación string del modelo."""
        expected_str = f"{unidad_medida.codigo} - {unidad_medida.descripcion}"
        assert str(unidad_medida) == expected_str

    @pytest.mark.property
    def test_display_name_property(self, unidad_medida):
        """Prueba la propiedad display_name."""
        assert unidad_medida.display_name == str(unidad_medida)
        expected_display = f"{unidad_medida.codigo} - {unidad_medida.descripcion}"
        assert unidad_medida.display_name == expected_display

    @pytest.mark.relationship
    def test_dian_unidad_optional(self):
        """Prueba que dian_unidad es opcional."""
        # Debe poder crear sin el campo ForeignKey
        obj = UnidadDeMedida.objects.create(codigo="TEST", descripcion="Test")
        assert obj is not None
        assert obj.dian_unidad is None

    @pytest.mark.relationship
    def test_dian_unidad_related_name(self, unidad_dian):
        """Prueba que el related_name funciona correctamente."""
        unidad_medida = UnidadDeMedidaFactory(dian_unidad=unidad_dian)

        # Verificar que el related_name funciona
        unidades = unidad_dian.unidades_de_medida.all()
        assert unidad_medida in unidades

    @pytest.mark.relationship
    def test_dian_unidad_set_null_on_delete(self, unidad_dian):
        """Prueba que dian_unidad se establece a NULL al eliminar la unidad DIAN."""
        unidad_medida = UnidadDeMedidaFactory(dian_unidad=unidad_dian)
        assert unidad_medida.dian_unidad == unidad_dian

        # Eliminar la unidad DIAN
        unidad_dian.delete()

        # Refrescar desde la base de datos
        unidad_medida.refresh_from_db()
        assert unidad_medida.dian_unidad is None

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert UnidadDeMedida._meta.app_label == "core"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert UnidadDeMedida._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert UnidadDeMedida._meta.verbose_name == "unidad de medida"
        assert UnidadDeMedida._meta.verbose_name_plural == "unidades de medida"

    @pytest.mark.model
    def test_order_by_descripcion_coloca_und_primero(self):
        """UND debe listarse primero aunque su descripción sea minúscula."""
        UnidadDeMedida.objects.create(codigo="KG", descripcion="kilogramo")
        UnidadDeMedida.objects.create(codigo="ML", descripcion="mililitro")
        unidad = UnidadDeMedida.objects.create(codigo="UND", descripcion="unidad")
        UnidadDeMedida.objects.create(codigo="BOT", descripcion="botella")

        descripciones = list(
            UnidadDeMedida.objects.order_by_descripcion().values_list(
                "descripcion", flat=True
            )
        )

        assert descripciones[0] == unidad.descripcion
        assert descripciones[1:] == ["botella", "kilogramo", "mililitro"]
