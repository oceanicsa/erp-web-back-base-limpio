"""
Pruebas unitarias para el modelo FormaDePagoPlazo.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import ForeignKeyMixin, ModelMetaMixin, TimestampsMixin
from ewoa.inventory.models.forma_pago import FormaDePagoPlazo
from ewoa.inventory.tests.factories import FormaDePagoFactory, FormaDePagoPlazoFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestFormaDePagoPlazo(TimestampsMixin, ForeignKeyMixin, ModelMetaMixin):
    """Pruebas para el modelo FormaDePagoPlazo."""

    model_class = FormaDePagoPlazo
    expected_verbose_name = "forma de pago plazo"
    expected_verbose_name_plural = "formas de pago plazo"
    expected_ordering = ["forma_de_pago", "plazo"]

    # Para ForeignKeyMixin - FormaDePago no tiene related_name definido
    related_factory = FormaDePagoFactory
    foreign_key_field = "forma_de_pago"
    related_name = "plazos"

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return FormaDePagoPlazoFactory(**kwargs)

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente."""
        related_obj = self.related_factory()
        obj = FormaDePagoPlazoFactory(**{self.foreign_key_field: related_obj})

        # Verificar que el related_name funciona
        related_objects = getattr(related_obj, self.related_name).all()
        assert obj in related_objects

    @pytest.fixture
    def forma_pago_plazo(self):
        """Fixture para crear una forma de pago plazo de prueba."""
        return FormaDePagoPlazoFactory()

    @pytest.mark.field
    def test_plazo_required(self):
        """Prueba que plazo es requerido."""
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(forma_de_pago=FormaDePagoFactory())
            obj.full_clean()

    @pytest.mark.field
    def test_plazo_positive_integer(self):
        """Prueba que plazo acepta enteros positivos."""
        forma_pago = FormaDePagoFactory()
        plazo = FormaDePagoPlazoFactory(forma_de_pago=forma_pago, plazo=30)
        assert plazo.plazo == 30

    @pytest.mark.field
    def test_plazo_zero_not_allowed(self):
        """Prueba que plazo no acepta cero."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(forma_de_pago=forma_pago, plazo=0)
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valor_required(self):
        """Prueba que porcentaje_valor es requerido."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(forma_de_pago=forma_pago, plazo=30)
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valor_min_value_validator(self):
        """Prueba que porcentaje_valor no puede ser menor que 0."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(
                forma_de_pago=forma_pago,
                plazo=30,
                porcentaje_valor=Decimal("-0.01"),
                porcentaje_iva=Decimal("10.00"),
            )
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valor_max_value_validator(self):
        """Prueba que porcentaje_valor no puede ser mayor que 100."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(
                forma_de_pago=forma_pago,
                plazo=30,
                porcentaje_valor=Decimal("100.01"),
                porcentaje_iva=Decimal("10.00"),
            )
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_valor_valid_range(self):
        """Prueba que porcentaje_valor acepta valores válidos."""
        forma_pago = FormaDePagoFactory()

        # Valor mínimo
        plazo1 = FormaDePagoPlazoFactory(
            forma_de_pago=forma_pago,
            plazo=30,
            porcentaje_valor=Decimal("0.00"),
            porcentaje_iva=Decimal("10.00"),
        )
        assert plazo1.porcentaje_valor == Decimal("0.00")

        # Valor máximo
        plazo2 = FormaDePagoPlazoFactory(
            forma_de_pago=forma_pago,
            plazo=60,
            porcentaje_valor=Decimal("100.00"),
            porcentaje_iva=Decimal("20.00"),
        )
        assert plazo2.porcentaje_valor == Decimal("100.00")

    @pytest.mark.field
    def test_porcentaje_iva_required(self):
        """Prueba que porcentaje_iva es requerido."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(
                forma_de_pago=forma_pago, plazo=30, porcentaje_valor=Decimal("50.00")
            )
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_iva_min_value_validator(self):
        """Prueba que porcentaje_iva no puede ser menor que 0."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(
                forma_de_pago=forma_pago,
                plazo=30,
                porcentaje_valor=Decimal("50.00"),
                porcentaje_iva=Decimal("-0.01"),
            )
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_iva_max_value_validator(self):
        """Prueba que porcentaje_iva no puede ser mayor que 100."""
        forma_pago = FormaDePagoFactory()
        with pytest.raises(ValidationError):
            obj = FormaDePagoPlazo(
                forma_de_pago=forma_pago,
                plazo=30,
                porcentaje_valor=Decimal("50.00"),
                porcentaje_iva=Decimal("100.01"),
            )
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_iva_valid_range(self):
        """Prueba que porcentaje_iva acepta valores válidos."""
        forma_pago = FormaDePagoFactory()

        # Valor mínimo
        plazo1 = FormaDePagoPlazoFactory(
            forma_de_pago=forma_pago,
            plazo=30,
            porcentaje_valor=Decimal("50.00"),
            porcentaje_iva=Decimal("0.00"),
        )
        assert plazo1.porcentaje_iva == Decimal("0.00")

        # Valor máximo
        plazo2 = FormaDePagoPlazoFactory(
            forma_de_pago=forma_pago,
            plazo=60,
            porcentaje_valor=Decimal("50.00"),
            porcentaje_iva=Decimal("100.00"),
        )
        assert plazo2.porcentaje_iva == Decimal("100.00")

    @pytest.mark.field
    def test_decimal_places_precision(self):
        """Prueba la precisión decimal de los campos."""
        forma_pago = FormaDePagoFactory()
        plazo = FormaDePagoPlazoFactory(
            forma_de_pago=forma_pago,
            plazo=30,
            porcentaje_valor=Decimal("25.50"),
            porcentaje_iva=Decimal("19.25"),
        )

        assert plazo.porcentaje_valor == Decimal("25.50")
        assert plazo.porcentaje_iva == Decimal("19.25")

    @pytest.mark.relationship
    def test_forma_de_pago_required(self):
        """Prueba que forma_de_pago es requerido."""
        with pytest.raises(IntegrityError):
            FormaDePagoPlazo.objects.create(
                plazo=30,
                porcentaje_valor=Decimal("50.00"),
                porcentaje_iva=Decimal("10.00"),
            )

    @pytest.mark.relationship
    def test_forma_de_pago_cascade_delete(self):
        """Prueba que se elimina al eliminar la forma de pago."""
        forma_pago = FormaDePagoFactory()
        plazo = FormaDePagoPlazoFactory(forma_de_pago=forma_pago)

        forma_pago.delete()

        # Verificar que el plazo fue eliminado
        with pytest.raises(FormaDePagoPlazo.DoesNotExist):
            plazo.refresh_from_db()

    @pytest.mark.method
    def test_str_representation(self, forma_pago_plazo):
        """Prueba la representación string del modelo."""
        expected_str = f"{forma_pago_plazo.forma_de_pago} - {forma_pago_plazo.plazo}"
        assert str(forma_pago_plazo) == expected_str

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert FormaDePagoPlazo._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert FormaDePagoPlazo._meta.verbose_name == "forma de pago plazo"
        assert FormaDePagoPlazo._meta.verbose_name_plural == "formas de pago plazo"
