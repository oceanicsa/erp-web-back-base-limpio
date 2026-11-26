"""
Pruebas unitarias para el modelo DianTarifaIva.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.tests.factories import DianTarifaIvaFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDianTarifaIva(
    DescripcionFieldMixin, TimestampsMixin, ModelMetaMixin, ActivoFieldMixin
):
    """Pruebas para el modelo DianTarifaIva."""

    model_class = DianTarifaIva
    expected_verbose_name = "Tarifa de impuesto al valor agregado Dian"
    expected_verbose_name_plural = "Tarifas de impuesto al valor agregado Dian"
    expected_ordering = ["porcentaje"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return DianTarifaIvaFactory(**kwargs)

    # Sobrescribir métodos de mixins que no aplican para este modelo
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion - sobrescrito para DianTarifaIva."""
        obj = DianTarifaIvaFactory(descripcion="Test Descripción")
        assert str(obj) == "Test Descripción"

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name - sobrescrito para DianTarifaIva."""
        obj = DianTarifaIvaFactory(descripcion="Test Descripción")
        assert obj.display_name == "Test Descripción"

    @pytest.fixture
    def dian_tasa_iva(self):
        """Fixture para crear una tasa IVA DIAN de prueba."""
        return DianTarifaIvaFactory()

    @pytest.mark.field
    def test_porcentaje_required(self):
        """Prueba que porcentaje es requerido."""
        with pytest.raises(ValidationError):
            obj = DianTarifaIva(descripcion="Test")
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_min_value_validator(self):
        """Prueba que porcentaje no puede ser menor que 0."""
        with pytest.raises(ValidationError):
            obj = DianTarifaIva(descripcion="Test", porcentaje=Decimal("-0.01"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_max_value_validator(self):
        """Prueba que porcentaje no puede ser mayor que 100."""
        with pytest.raises(ValidationError):
            obj = DianTarifaIva(descripcion="Test", porcentaje=Decimal("100.01"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valid_range(self):
        """Prueba que porcentaje acepta valores válidos."""
        # Valor mínimo
        tasa1 = DianTarifaIvaFactory(porcentaje=Decimal("0.00"))
        assert tasa1.porcentaje == Decimal("0.00")

        # Valor máximo
        tasa2 = DianTarifaIvaFactory(porcentaje=Decimal("100.00"))
        assert tasa2.porcentaje == Decimal("100.00")

        # Valor intermedio
        tasa3 = DianTarifaIvaFactory(porcentaje=Decimal("19.00"))
        assert tasa3.porcentaje == Decimal("19.00")

    @pytest.mark.field
    def test_porcentaje_decimal_places(self):
        """Prueba que porcentaje acepta 2 decimales."""
        tasa = DianTarifaIvaFactory(porcentaje=Decimal("19.25"))
        assert tasa.porcentaje == Decimal("19.25")

    @pytest.mark.field
    def test_exento_default_false(self):
        """Prueba que exento es False por defecto."""
        tasa = DianTarifaIvaFactory()
        assert tasa.exento is False

    @pytest.mark.field
    def test_exento_can_be_true(self):
        """Prueba que exento puede ser True."""
        tasa = DianTarifaIvaFactory(exento=True)
        assert tasa.exento is True

    @pytest.mark.field
    def test_excluido_default_false(self):
        """Prueba que excluido es False por defecto."""
        tasa = DianTarifaIvaFactory()
        assert tasa.excluido is False

    @pytest.mark.field
    def test_excluido_can_be_true(self):
        """Prueba que excluido puede ser True."""
        tasa = DianTarifaIvaFactory(excluido=True)
        assert tasa.excluido is True

    @pytest.mark.method
    def test_str_representation(self, dian_tasa_iva):
        """Prueba la representación string del modelo."""
        assert str(dian_tasa_iva) == dian_tasa_iva.descripcion

    @pytest.mark.method
    def test_repr_representation(self, dian_tasa_iva):
        """Prueba la representación repr del modelo."""
        expected_repr = f"DianTarifaIva(descripcion={dian_tasa_iva.descripcion}, porcentaje={dian_tasa_iva.porcentaje}, exento={dian_tasa_iva.exento}, excluido={dian_tasa_iva.excluido})"
        assert repr(dian_tasa_iva) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, dian_tasa_iva):
        """Prueba la propiedad display_name."""
        assert dian_tasa_iva.display_name == dian_tasa_iva.descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert DianTarifaIva._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert DianTarifaIva._meta.ordering == ["porcentaje"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            DianTarifaIva._meta.verbose_name
            == "Tarifa de impuesto al valor agregado Dian"
        )
        assert (
            DianTarifaIva._meta.verbose_name_plural
            == "Tarifas de impuesto al valor agregado Dian"
        )
