"""
Pruebas unitarias para el modelo DianTarifaInc.
"""

from decimal import Decimal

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
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc
from ewoa.inventory.tests.factories import DianTarifaIncFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDianTarifaInc(
    DescripcionFieldMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
    ModelMetaMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo DianTarifaInc."""

    model_class = DianTarifaInc
    expected_verbose_name = "tarifa de impuesto nacional al consumo Dian"
    expected_verbose_name_plural = "tarifas de impuesto nacional al consumo Dian"
    expected_ordering = ["porcentaje"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return DianTarifaIncFactory(**kwargs)

    # Sobrescribir métodos de mixins que no aplican para este modelo
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion - sobrescrito para DianTarifaInc."""
        obj = DianTarifaIncFactory(descripcion="Test Descripción")
        # DianTarifaInc tiene formato "descripcion (porcentaje%)"
        expected_str = f"Test Descripción ({obj.porcentaje}%)"
        assert str(obj) == expected_str

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name - sobrescrito para DianTarifaInc."""
        obj = DianTarifaIncFactory(descripcion="Test Descripción")
        # DianTarifaInc tiene formato "descripcion (porcentaje%)"
        expected_display = f"Test Descripción ({obj.porcentaje}%)"
        assert obj.display_name == expected_display

    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba que unique_together funciona correctamente - sobrescrito para DianTarifaInc."""
        # Crear primer objeto
        DianTarifaIncFactory(descripcion="Test Tarifa INC", porcentaje=Decimal("10.00"))

        # Intentar crear segundo objeto con mismos valores
        with pytest.raises(IntegrityError):
            DianTarifaIncFactory(
                descripcion="Test Tarifa INC", porcentaje=Decimal("10.00")
            )

    @pytest.fixture
    def unique_together_data(self):
        """Fixture para datos de unique_together."""
        return {
            "descripcion": "Test Tarifa INC",
            "porcentaje": Decimal("10.00"),
        }

    @pytest.fixture
    def dian_tarifa_inc(self):
        """Fixture para crear una tarifa INC DIAN de prueba."""
        return DianTarifaIncFactory()

    @pytest.mark.field
    def test_porcentaje_required(self):
        """Prueba que porcentaje es requerido."""
        with pytest.raises(ValidationError):
            obj = DianTarifaInc(descripcion="Test")
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_unique(self):
        """Prueba que porcentaje es único."""
        DianTarifaIncFactory(porcentaje=Decimal("10.00"))
        with pytest.raises(IntegrityError):
            DianTarifaIncFactory(porcentaje=Decimal("10.00"))

    @pytest.mark.field
    def test_porcentaje_min_value_validator(self):
        """Prueba que porcentaje no puede ser menor que 0."""
        with pytest.raises(ValidationError):
            obj = DianTarifaInc(descripcion="Test", porcentaje=Decimal("-0.01"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_max_value_validator(self):
        """Prueba que porcentaje no puede ser mayor que 100."""
        with pytest.raises(ValidationError):
            obj = DianTarifaInc(descripcion="Test", porcentaje=Decimal("100.01"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valid_range(self):
        """Prueba que porcentaje acepta valores válidos."""
        # Valor mínimo
        tarifa1 = DianTarifaIncFactory(porcentaje=Decimal("0.00"))
        assert tarifa1.porcentaje == Decimal("0.00")

        # Valor máximo
        tarifa2 = DianTarifaIncFactory(porcentaje=Decimal("100.00"))
        assert tarifa2.porcentaje == Decimal("100.00")

        # Valor intermedio
        tarifa3 = DianTarifaIncFactory(porcentaje=Decimal("5.00"))
        assert tarifa3.porcentaje == Decimal("5.00")

    @pytest.mark.field
    def test_porcentaje_decimal_places(self):
        """Prueba que porcentaje acepta 2 decimales."""
        tarifa = DianTarifaIncFactory(porcentaje=Decimal("5.25"))
        assert tarifa.porcentaje == Decimal("5.25")

    @pytest.mark.method
    def test_str_representation(self, dian_tarifa_inc):
        """Prueba la representación string del modelo."""
        expected_str = f"{dian_tarifa_inc.descripcion} ({dian_tarifa_inc.porcentaje}%)"
        assert str(dian_tarifa_inc) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, dian_tarifa_inc):
        """Prueba la representación repr del modelo."""
        expected_repr = f"DianTarifaInc(descripcion={dian_tarifa_inc.descripcion}, porcentaje={dian_tarifa_inc.porcentaje})"
        assert repr(dian_tarifa_inc) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, dian_tarifa_inc):
        """Prueba la propiedad display_name."""
        expected_display = (
            f"{dian_tarifa_inc.descripcion} ({dian_tarifa_inc.porcentaje}%)"
        )
        assert dian_tarifa_inc.display_name == expected_display

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert DianTarifaInc._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert DianTarifaInc._meta.ordering == ["porcentaje"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            DianTarifaInc._meta.verbose_name
            == "tarifa de impuesto nacional al consumo Dian"
        )
        assert (
            DianTarifaInc._meta.verbose_name_plural
            == "tarifas de impuesto nacional al consumo Dian"
        )

    @pytest.mark.model
    def test_meta_unique_together(self):
        """Prueba que unique_together está configurado correctamente."""
        # DianTarifaInc no tiene unique_together, solo porcentaje es unique
        assert DianTarifaInc._meta.unique_together == ()
