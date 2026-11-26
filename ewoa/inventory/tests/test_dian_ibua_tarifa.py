"""
Pruebas unitarias para el modelo DianIbuaTarifa.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ForeignKeyMixin,
    ModelMetaMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.tasa_impuestos import DianIbuaTarifa
from ewoa.inventory.tests.factories import (
    DianIbuaImpuestoFactory,
    DianIbuaTarifaFactory,
)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDianIbuaTarifa(
    TimestampsMixin, ForeignKeyMixin, UniqueTogetherMixin, ModelMetaMixin
):
    """Pruebas para el modelo DianIbuaTarifa."""

    model_class = DianIbuaTarifa
    expected_verbose_name = "tarifa de Impuesto a las bebidas azucaradas Dian"
    expected_verbose_name_plural = "tarifas de Impuesto a las bebidas azucaradas Dian"
    expected_ordering = ["anio"]

    # Para ForeignKeyMixin
    related_factory = DianIbuaImpuestoFactory
    foreign_key_field = "ibua_rango_gramo"
    related_name = None  # No tiene related_name definido

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return DianIbuaTarifaFactory(**kwargs)

    # Sobrescribir método de ForeignKeyMixin que no aplica para este modelo
    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente - sobrescrito para DianIbuaTarifa."""
        related_obj = self.related_factory()
        obj = DianIbuaTarifaFactory(**{self.foreign_key_field: related_obj})

        # DianIbuaTarifa no tiene related_name definido, así que solo verificamos que la relación funciona
        assert obj.ibua_rango_gramo == related_obj

    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba que unique_together funciona correctamente - sobrescrito para DianIbuaTarifa."""
        rango = DianIbuaImpuestoFactory()

        # Crear primer objeto
        DianIbuaTarifaFactory(anio=2025, ibua_rango_gramo=rango)

        # Intentar crear segundo objeto con mismos valores
        with pytest.raises(IntegrityError):
            DianIbuaTarifaFactory(anio=2025, ibua_rango_gramo=rango)

    @pytest.fixture
    def unique_together_data(self):
        """Fixture para datos de unique_together."""
        rango = DianIbuaImpuestoFactory()
        return {
            "anio": 2025,
            "ibua_rango_gramo": rango,
        }

    @pytest.fixture
    def dian_ibua_tarifa(self):
        """Fixture para crear una tarifa IBUA DIAN de prueba."""
        return DianIbuaTarifaFactory()

    @pytest.fixture
    def dian_ibua_impuesto(self):
        """Fixture para crear un impuesto IBUA DIAN de prueba."""
        return DianIbuaImpuestoFactory()

    @pytest.mark.field
    def test_anio_required(self):
        """Prueba que anio es requerido."""
        with pytest.raises(ValidationError):
            obj = DianIbuaTarifa()
            obj.full_clean()

    @pytest.mark.field
    def test_anio_min_value_validator(self):
        """Prueba que anio no puede ser menor que 2025."""
        with pytest.raises(ValidationError):
            obj = DianIbuaTarifa(anio=2024)
            obj.full_clean()

    @pytest.mark.field
    def test_anio_max_value_validator(self):
        """Prueba que anio no puede ser mayor que 3000."""
        with pytest.raises(ValidationError):
            obj = DianIbuaTarifa(anio=3001)
            obj.full_clean()

    @pytest.mark.field
    def test_anio_valid_range(self):
        """Prueba que anio acepta valores válidos."""
        # Valor mínimo
        tarifa1 = DianIbuaTarifaFactory(anio=2025)
        assert tarifa1.anio == 2025

        # Valor máximo
        tarifa2 = DianIbuaTarifaFactory(anio=3000)
        assert tarifa2.anio == 3000

        # Valor intermedio
        tarifa3 = DianIbuaTarifaFactory(anio=2030)
        assert tarifa3.anio == 2030

    @pytest.mark.field
    def test_tarifa_required(self):
        """Prueba que tarifa es requerido."""
        with pytest.raises(ValidationError):
            obj = DianIbuaTarifa(anio=2025)
            obj.full_clean()

    @pytest.mark.field
    def test_tarifa_decimal_places(self):
        """Prueba que tarifa acepta 2 decimales."""
        tarifa = DianIbuaTarifaFactory(tarifa=Decimal("10.25"))
        assert tarifa.tarifa == Decimal("10.25")

    @pytest.mark.field
    def test_tarifa_positive_value(self):
        """Prueba que tarifa puede ser un valor positivo."""
        tarifa = DianIbuaTarifaFactory(tarifa=Decimal("15.50"))
        assert tarifa.tarifa == Decimal("15.50")

    @pytest.mark.relationship
    def test_ibua_rango_gramo_required(self):
        """Prueba que ibua_rango_gramo es requerido."""
        with pytest.raises(IntegrityError):
            DianIbuaTarifa.objects.create(anio=2025, tarifa=Decimal("10.00"))

    @pytest.mark.relationship
    def test_ibua_rango_gramo_cascade_delete(self, dian_ibua_impuesto):
        """Prueba que DianIbuaTarifa se elimina en cascada al eliminar DianIbuaImpuesto."""
        tarifa = DianIbuaTarifaFactory(ibua_rango_gramo=dian_ibua_impuesto)

        dian_ibua_impuesto.delete()

        # Verificar que la tarifa fue eliminada
        with pytest.raises(DianIbuaTarifa.DoesNotExist):
            DianIbuaTarifa.objects.get(id=tarifa.id)

    @pytest.mark.method
    def test_str_representation(self, dian_ibua_tarifa):
        """Prueba la representación string del modelo."""
        expected_str = (
            f"{dian_ibua_tarifa.anio} ({dian_ibua_tarifa.ibua_rango_gramo.descripcion})"
        )
        assert str(dian_ibua_tarifa) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, dian_ibua_tarifa):
        """Prueba la representación repr del modelo."""
        expected_repr = f"DianIbuaTarifa(anio={dian_ibua_tarifa.anio}, ibua_rango_gramo={dian_ibua_tarifa.ibua_rango_gramo}, tarifa={dian_ibua_tarifa.tarifa})"
        assert repr(dian_ibua_tarifa) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, dian_ibua_tarifa):
        """Prueba la propiedad display_name."""
        expected_display = (
            f"{dian_ibua_tarifa.anio} ({dian_ibua_tarifa.ibua_rango_gramo.descripcion})"
        )
        assert dian_ibua_tarifa.display_name == expected_display

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert DianIbuaTarifa._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert DianIbuaTarifa._meta.ordering == ["anio"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            DianIbuaTarifa._meta.verbose_name
            == "tarifa de Impuesto a las bebidas azucaradas Dian"
        )
        assert (
            DianIbuaTarifa._meta.verbose_name_plural
            == "tarifas de Impuesto a las bebidas azucaradas Dian"
        )

    @pytest.mark.model
    def test_meta_unique_together(self):
        """Prueba que unique_together está configurado correctamente."""
        assert DianIbuaTarifa._meta.unique_together == (("anio", "ibua_rango_gramo"),)
