"""
Pruebas unitarias para el modelo DianIbuaImpuesto.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.tasa_impuestos import DianIbuaImpuesto
from ewoa.inventory.tests.factories import DianIbuaImpuestoFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDianIbuaImpuesto(
    DescripcionFieldMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
    ModelMetaMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo DianIbuaImpuesto."""

    model_class = DianIbuaImpuesto
    expected_verbose_name = "tarifa de Impuesto a las bebidas azucaradas Dian"
    expected_verbose_name_plural = "tarifas de Impuesto a las bebidas azucaradas Dian"
    expected_ordering = ["orden"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return DianIbuaImpuestoFactory(**kwargs)

    # Sobrescribir métodos de mixins que no aplican para este modelo
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion - sobrescrito para DianIbuaImpuesto."""
        obj = DianIbuaImpuestoFactory(descripcion="Test Descripción")
        # DianIbuaImpuesto tiene formato "descripcion (orden)"
        expected_str = f"Test Descripción ({obj.orden})"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name - sobrescrito para DianIbuaImpuesto."""
        obj = DianIbuaImpuestoFactory(descripcion="Test Descripción")
        # DianIbuaImpuesto tiene formato "descripcion (orden)"
        expected_display = f"Test Descripción ({obj.orden})"
        assert obj.display_name == expected_display

    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba que unique_together funciona correctamente - sobrescrito para DianIbuaImpuesto."""
        # Crear primer objeto
        DianIbuaImpuestoFactory(descripcion="Test Rango", orden=1)

        # Intentar crear segundo objeto con mismos valores
        with pytest.raises(IntegrityError):
            DianIbuaImpuestoFactory(descripcion="Test Rango", orden=1)

    @pytest.fixture
    def unique_together_data(self):
        """Fixture para datos de unique_together."""
        return {
            "descripcion": "Test Rango",
            "orden": 1,
        }

    @pytest.fixture
    def dian_ibua_impuesto(self):
        """Fixture para crear un impuesto IBUA DIAN de prueba."""
        return DianIbuaImpuestoFactory()

    @pytest.mark.field
    def test_orden_required(self):
        """Prueba que orden es requerido."""
        with pytest.raises(ValidationError):
            obj = DianIbuaImpuesto(descripcion="Test")
            obj.full_clean()

    @pytest.mark.field
    def test_orden_unique(self):
        """Prueba que orden es único."""
        DianIbuaImpuestoFactory(orden=1)
        with pytest.raises(IntegrityError):
            DianIbuaImpuestoFactory(orden=1)

    @pytest.mark.field
    def test_orden_positive_integer(self):
        """Prueba que orden es un entero positivo."""
        impuesto = DianIbuaImpuestoFactory(orden=5)
        assert impuesto.orden == 5

    @pytest.mark.field
    def test_orden_zero_allowed(self):
        """Prueba que orden puede ser cero (no hay validadores automáticos)."""
        obj = DianIbuaImpuesto(descripcion="Test", orden=0)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()
        assert obj.orden == 0

    @pytest.mark.field
    def test_orden_negative_allowed(self):
        """Prueba que orden puede ser negativo (no hay validadores automáticos)."""
        obj = DianIbuaImpuesto(descripcion="Test", orden=-1)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()
        assert obj.orden == -1

    @pytest.mark.method
    def test_str_representation(self, dian_ibua_impuesto):
        """Prueba la representación string del modelo."""
        expected_str = f"{dian_ibua_impuesto.descripcion} ({dian_ibua_impuesto.orden})"
        assert str(dian_ibua_impuesto) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, dian_ibua_impuesto):
        """Prueba la representación repr del modelo."""
        expected_repr = f"DianIbuaImpuesto(descripcion={dian_ibua_impuesto.descripcion}, orden={dian_ibua_impuesto.orden})"
        assert repr(dian_ibua_impuesto) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, dian_ibua_impuesto):
        """Prueba la propiedad display_name."""
        expected_display = (
            f"{dian_ibua_impuesto.descripcion} ({dian_ibua_impuesto.orden})"
        )
        assert dian_ibua_impuesto.display_name == expected_display

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert DianIbuaImpuesto._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert DianIbuaImpuesto._meta.ordering == ["orden"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            DianIbuaImpuesto._meta.verbose_name
            == "tarifa de Impuesto a las bebidas azucaradas Dian"
        )
        assert (
            DianIbuaImpuesto._meta.verbose_name_plural
            == "tarifas de Impuesto a las bebidas azucaradas Dian"
        )

    @pytest.mark.model
    def test_meta_unique_together(self):
        """Prueba que unique_together está configurado correctamente."""
        assert DianIbuaImpuesto._meta.unique_together == (("orden", "descripcion"),)
