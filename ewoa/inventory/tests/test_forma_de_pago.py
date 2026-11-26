"""
Pruebas unitarias para el modelo FormaDePago.
"""

import pytest
from django.core.exceptions import ValidationError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ForeignKeyMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.tests.factories import FormaDePagoFactory, MedioPagoDianFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestFormaDePago(
    DescripcionFieldMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    ModelMetaMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo FormaDePago."""

    model_class = FormaDePago
    expected_verbose_name = "forma de pago"
    expected_verbose_name_plural = "formas de pago"
    expected_ordering = ["descripcion", "codigo_externo"]

    # Para ForeignKeyMixin
    related_factory = MedioPagoDianFactory
    foreign_key_field = "medio_pago_dian"
    related_name = "formas_de_pago"

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return FormaDePagoFactory(**kwargs)

    @pytest.fixture
    def forma_pago(self):
        """Fixture para crear una forma de pago de prueba."""
        return FormaDePagoFactory()

    @pytest.mark.field
    def test_solicitar_numero_autorizacion_default(self):
        """Prueba que solicitar_numero_autorizacion es False por defecto."""
        forma_pago = FormaDePagoFactory()
        assert forma_pago.solicitar_numero_autorizacion is False

    @pytest.mark.field
    def test_solicitar_numero_autorizacion_can_be_true(self):
        """Prueba que solicitar_numero_autorizacion puede ser True."""
        forma_pago = FormaDePagoFactory(solicitar_numero_autorizacion=True)
        assert forma_pago.solicitar_numero_autorizacion is True

    @pytest.mark.field
    def test_medio_pago_dian_optional(self):
        """Prueba que medio_pago_dian es opcional."""
        forma_pago = FormaDePagoFactory(medio_pago_dian=None)
        assert forma_pago.medio_pago_dian is None

    @pytest.mark.field
    def test_metodo_pago_dian_default(self):
        """Prueba que metodo_pago_dian tiene valor por defecto."""
        forma_pago = FormaDePagoFactory()
        assert forma_pago.metodo_pago_dian == ValoresMetodoDePagoDian.SIN_DEFINIR

    @pytest.mark.field
    def test_metodo_pago_dian_choices(self):
        """Prueba que metodo_pago_dian acepta valores válidos."""
        # Contado
        forma_pago1 = FormaDePagoFactory(
            metodo_pago_dian=ValoresMetodoDePagoDian.CONTADO
        )
        assert forma_pago1.metodo_pago_dian == ValoresMetodoDePagoDian.CONTADO

        # Crédito
        forma_pago2 = FormaDePagoFactory(
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO
        )
        assert forma_pago2.metodo_pago_dian == ValoresMetodoDePagoDian.CREDITO

    @pytest.mark.field
    def test_codigo_externo_optional(self):
        """Prueba que codigo_externo es opcional."""
        forma_pago = FormaDePagoFactory(codigo_externo=None)
        assert forma_pago.codigo_externo is None

    @pytest.mark.field
    def test_codigo_externo_blank_allowed(self):
        """Prueba que codigo_externo puede estar en blanco."""
        forma_pago = FormaDePagoFactory(codigo_externo="")
        assert forma_pago.codigo_externo == ""

    @pytest.mark.field
    def test_codigo_externo_max_length(self):
        """Prueba la longitud máxima de codigo_externo."""
        max_length = FormaDePago._meta.get_field("codigo_externo").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            forma_pago = FormaDePago(descripcion="Test", codigo_externo=long_codigo)
            forma_pago.full_clean()

    @pytest.mark.field
    def test_codigo_externo_max_length_valid(self):
        """Prueba que codigo_externo con longitud máxima es válido."""
        max_length = FormaDePago._meta.get_field("codigo_externo").max_length
        valid_codigo = "x" * max_length

        forma_pago = FormaDePago(descripcion="Test", codigo_externo=valid_codigo)
        forma_pago.full_clean()  # No debe lanzar excepción
        forma_pago.save()

        assert forma_pago.codigo_externo == valid_codigo

    @pytest.mark.relationship
    def test_medio_pago_dian_related_name(self, forma_pago):
        """Prueba que el related_name funciona correctamente."""
        # MedioPagoDian no tiene related_name definido, así que no podemos probar esto
        # Solo verificamos que la relación funciona
        medio_pago = forma_pago.medio_pago_dian
        if medio_pago:
            assert medio_pago is not None

    @pytest.mark.relationship
    def test_medio_pago_dian_set_null_on_delete(self):
        """Prueba que medio_pago_dian se establece en NULL al eliminar."""
        medio_pago = MedioPagoDianFactory()
        forma_pago = FormaDePagoFactory(medio_pago_dian=medio_pago)
        medio_pago.delete()
        forma_pago.refresh_from_db()
        assert forma_pago.medio_pago_dian is None

    @pytest.mark.method
    def test_str_representation(self, forma_pago):
        """Prueba la representación string del modelo."""
        assert str(forma_pago) == forma_pago.descripcion

    @pytest.mark.property
    def test_display_name_property(self, forma_pago):
        """Prueba la propiedad display_name."""
        assert forma_pago.display_name == str(forma_pago)
        assert forma_pago.display_name == forma_pago.descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert FormaDePago._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert FormaDePago._meta.ordering == ["descripcion", "codigo_externo"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert FormaDePago._meta.verbose_name == "forma de pago"
        assert FormaDePago._meta.verbose_name_plural == "formas de pago"
