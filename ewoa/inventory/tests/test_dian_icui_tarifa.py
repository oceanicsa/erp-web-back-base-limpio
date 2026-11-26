"""
Pruebas unitarias para el modelo DianIcuiTarifa.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import ModelMetaMixin, TimestampsMixin
from ewoa.inventory.models.tasa_impuestos import DianIcuiTarifa
from ewoa.inventory.tests.factories import DianIcuiTarifaFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDianIcuiTarifa(TimestampsMixin, ModelMetaMixin):
    """Pruebas para el modelo DianIcuiTarifa."""

    model_class = DianIcuiTarifa
    expected_verbose_name = (
        "tarifa de Impuesto a los Productos Comestibles Ultraprocesados Dian"
    )
    expected_verbose_name_plural = (
        "tarifas de Impuesto a los Productos Comestibles Ultraprocesados Dian"
    )
    expected_ordering = ["anio"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return DianIcuiTarifaFactory(**kwargs)

    @pytest.fixture
    def dian_icui_tarifa(self):
        """Fixture para crear una tarifa ICUI DIAN de prueba."""
        return DianIcuiTarifaFactory()

    @pytest.mark.field
    def test_anio_required(self):
        """Prueba que anio es requerido."""
        with pytest.raises(ValidationError):
            obj = DianIcuiTarifa()
            obj.full_clean()

    @pytest.mark.field
    def test_anio_unique(self):
        """Prueba que anio es único."""
        DianIcuiTarifaFactory(anio=2025)
        with pytest.raises(IntegrityError):
            DianIcuiTarifaFactory(anio=2025)

    @pytest.mark.field
    def test_anio_min_value_validator(self):
        """Prueba que anio no puede ser menor que 2025."""
        with pytest.raises(ValidationError):
            obj = DianIcuiTarifa(anio=2024)
            obj.full_clean()

    @pytest.mark.field
    def test_anio_max_value_validator(self):
        """Prueba que anio no puede ser mayor que 3000."""
        with pytest.raises(ValidationError):
            obj = DianIcuiTarifa(anio=3001)
            obj.full_clean()

    @pytest.mark.field
    def test_anio_valid_range(self):
        """Prueba que anio acepta valores válidos."""
        # Valor mínimo
        tarifa1 = DianIcuiTarifaFactory(anio=2025)
        assert tarifa1.anio == 2025

        # Valor máximo
        tarifa2 = DianIcuiTarifaFactory(anio=3000)
        assert tarifa2.anio == 3000

        # Valor intermedio
        tarifa3 = DianIcuiTarifaFactory(anio=2030)
        assert tarifa3.anio == 2030

    @pytest.mark.field
    def test_tarifa_required(self):
        """Prueba que tarifa es requerido."""
        with pytest.raises(ValidationError):
            obj = DianIcuiTarifa(anio=2025)
            obj.full_clean()

    @pytest.mark.field
    def test_tarifa_decimal_places(self):
        """Prueba que tarifa acepta 2 decimales."""
        tarifa = DianIcuiTarifaFactory(tarifa=Decimal("5.25"))
        assert tarifa.tarifa == Decimal("5.25")

    @pytest.mark.field
    def test_tarifa_positive_value(self):
        """Prueba que tarifa puede ser un valor positivo."""
        tarifa = DianIcuiTarifaFactory(tarifa=Decimal("10.50"))
        assert tarifa.tarifa == Decimal("10.50")

    @pytest.mark.method
    def test_str_representation(self, dian_icui_tarifa):
        """Prueba la representación string del modelo."""
        expected_str = f"{dian_icui_tarifa.anio} - {dian_icui_tarifa.tarifa}"
        assert str(dian_icui_tarifa) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, dian_icui_tarifa):
        """Prueba la representación repr del modelo."""
        expected_repr = f"DianIcuiTarifa(anio={dian_icui_tarifa.anio}, tarifa={dian_icui_tarifa.tarifa})"
        assert repr(dian_icui_tarifa) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, dian_icui_tarifa):
        """Prueba la propiedad display_name."""
        expected_display = f"{dian_icui_tarifa.anio} - {dian_icui_tarifa.tarifa}"
        assert dian_icui_tarifa.display_name == expected_display

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert DianIcuiTarifa._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert DianIcuiTarifa._meta.ordering == ["anio"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            DianIcuiTarifa._meta.verbose_name
            == "tarifa de Impuesto a los Productos Comestibles Ultraprocesados Dian"
        )
        assert (
            DianIcuiTarifa._meta.verbose_name_plural
            == "tarifas de Impuesto a los Productos Comestibles Ultraprocesados Dian"
        )
