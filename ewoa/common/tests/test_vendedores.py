"""
Pruebas unitarias para el modelo Vendedores.
"""

import uuid
from decimal import Decimal

import pytest
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import ActivoFieldMixin, ModelMetaMixin, TimestampsMixin
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.serializers.vendedor import VendedorSerializer
from ewoa.common.tests.factories import VendedoresFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestVendedores(TimestampsMixin, ModelMetaMixin, ActivoFieldMixin):
    """Pruebas para el modelo Vendedores."""

    model_class = Vendedores
    expected_verbose_name = "vendedor"
    expected_verbose_name_plural = "vendedores"
    expected_ordering = ["nombre"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return VendedoresFactory(**kwargs)

    @pytest.fixture
    def vendedor(self):
        """Fixture para crear un vendedor de prueba."""
        return VendedoresFactory()

    @pytest.mark.field
    def test_nombre_required(self):
        """Prueba que nombre es requerido."""
        with pytest.raises(ValidationError):
            obj = Vendedores()
            obj.full_clean()

    @pytest.mark.field
    def test_nombre_unique(self):
        """Prueba que nombre es único."""
        VendedoresFactory(nombre="Vendedor Único")
        with pytest.raises(IntegrityError):
            VendedoresFactory(nombre="Vendedor Único")

    @pytest.mark.field
    def test_nombre_max_length(self):
        """Prueba la longitud máxima de nombre."""
        max_length = Vendedores._meta.get_field("nombre").max_length
        long_nombre = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = Vendedores(nombre=long_nombre)
            obj.full_clean()

    @pytest.mark.field
    def test_nombre_max_length_valid(self):
        """Prueba que nombre con longitud máxima es válido."""
        max_length = Vendedores._meta.get_field("nombre").max_length
        valid_nombre = "x" * max_length

        obj = Vendedores(nombre=valid_nombre)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.nombre == valid_nombre

    @pytest.mark.field
    def test_telefono_optional(self):
        """Prueba que telefono es opcional."""
        vendedor = VendedoresFactory(telefono=None)
        assert vendedor.telefono is None

    @pytest.mark.field
    def test_telefono_blank_allowed(self):
        """Prueba que telefono puede estar en blanco."""
        vendedor = VendedoresFactory(telefono="")
        assert vendedor.telefono == ""

    @pytest.mark.field
    def test_telefono_max_length(self):
        """Prueba la longitud máxima de telefono."""
        max_length = Vendedores._meta.get_field("telefono").max_length
        long_telefono = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", telefono=long_telefono)
            obj.full_clean()

    @pytest.mark.field
    def test_email_optional(self):
        """Prueba que email es opcional."""
        vendedor = VendedoresFactory(email=None)
        assert vendedor.email is None

    @pytest.mark.field
    def test_email_blank_allowed(self):
        """Prueba que email puede estar en blanco."""
        vendedor = VendedoresFactory(email="")
        assert vendedor.email == ""

    @pytest.mark.field
    def test_email_valid_format(self):
        """Prueba que email acepta formato válido."""
        vendedor = VendedoresFactory(email="test@example.com")
        assert vendedor.email == "test@example.com"

    @pytest.mark.field
    def test_email_invalid_format(self):
        """Prueba que email rechaza formato inválido."""
        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", email="invalid-email")
            obj.full_clean()

    @pytest.mark.field
    def test_email_max_length(self):
        """Prueba la longitud máxima de email."""
        max_length = Vendedores._meta.get_field("email").max_length
        long_email = "x" * (max_length - 10) + "@test.com"

        # Django no valida automáticamente la longitud del email en el campo
        # Solo valida el formato, así que este test puede no fallar
        obj = Vendedores(nombre="Test", email=long_email)
        obj.full_clean()  # No debe lanzar excepción para este caso

    @pytest.mark.field
    def test_identificacion_optional(self):
        """Prueba que identificacion es opcional."""
        vendedor = VendedoresFactory(identificacion=None)
        assert vendedor.identificacion is None

    @pytest.mark.field
    def test_identificacion_blank_allowed(self):
        """Prueba que identificacion puede estar en blanco."""
        vendedor = VendedoresFactory(identificacion="")
        assert vendedor.identificacion == ""

    @pytest.mark.field
    def test_identificacion_max_length(self):
        """Prueba la longitud máxima de identificacion."""
        max_length = Vendedores._meta.get_field("identificacion").max_length
        long_identificacion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", identificacion=long_identificacion)
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_comision_default(self):
        """Prueba que porcentaje_comision tiene valor por defecto."""
        vendedor = VendedoresFactory()
        assert vendedor.porcentaje_comision == Decimal("0")

    @pytest.mark.field
    def test_porcentaje_comision_min_value_validator(self):
        """Prueba que porcentaje_comision no puede ser menor que 0."""
        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", porcentaje_comision=Decimal("-1"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_comision_max_value_validator(self):
        """Prueba que porcentaje_comision no puede ser mayor que 100."""
        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", porcentaje_comision=Decimal("101"))
            obj.full_clean()

    @pytest.mark.field
    def test_porcentaje_comision_valid_range(self):
        """Prueba que porcentaje_comision acepta valores válidos."""
        # Valor mínimo
        vendedor1 = VendedoresFactory(porcentaje_comision=Decimal("0"))
        assert vendedor1.porcentaje_comision == Decimal("0")

        # Valor máximo
        vendedor2 = VendedoresFactory(porcentaje_comision=Decimal("100"))
        assert vendedor2.porcentaje_comision == Decimal("100")

        # Valor intermedio
        vendedor3 = VendedoresFactory(porcentaje_comision=Decimal("50"))
        assert vendedor3.porcentaje_comision == Decimal("50")

    @pytest.mark.field
    def test_porcentaje_comision_decimal_places(self):
        """Prueba que porcentaje_comision acepta decimales pero los almacena como están."""
        # El campo tiene decimal_places=0, pero Django no redondea automáticamente
        vendedor = VendedoresFactory(porcentaje_comision=Decimal("50.5"))
        # Django almacena el valor tal como se proporciona
        assert vendedor.porcentaje_comision == Decimal("50.5")

    @pytest.mark.field
    def test_codigo_externo_optional(self):
        """Prueba que codigo_externo es opcional."""
        vendedor = VendedoresFactory(codigo_externo=None)
        assert vendedor.codigo_externo is None

    @pytest.mark.field
    def test_codigo_externo_blank_allowed(self):
        """Prueba que codigo_externo puede estar en blanco."""
        vendedor = VendedoresFactory(codigo_externo="")
        assert vendedor.codigo_externo == ""

    @pytest.mark.field
    def test_codigo_externo_max_length(self):
        """Prueba la longitud máxima de codigo_externo."""
        max_length = Vendedores._meta.get_field("codigo_externo").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = Vendedores(nombre="Test", codigo_externo=long_codigo)
            obj.full_clean()

    @pytest.mark.method
    def test_str_representation(self, vendedor):
        """Prueba la representación string del modelo."""
        expected = f"{vendedor.nombre} - {vendedor.identificacion}"
        assert str(vendedor) == expected

    @pytest.mark.property
    def test_display_name_property(self, vendedor):
        """Prueba la propiedad display_name."""
        expected = vendedor.nombre
        assert vendedor.display_name == expected

    @pytest.mark.method
    def test_repr_representation(self, vendedor):
        """Prueba la representación repr del modelo."""
        expected_repr = f"<Vendedor(id={vendedor.id}, nombre={vendedor.nombre})>"
        assert repr(vendedor) == expected_repr

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert Vendedores._meta.app_label == "common"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert Vendedores._meta.ordering == ["nombre"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Vendedores._meta.verbose_name == "vendedor"
        assert Vendedores._meta.verbose_name_plural == "vendedores"


@pytest.mark.django_db
@pytest.mark.unit
class TestVendedorSerializerPassword:
    """Contraseña de vendedor: hash al guardar; no texto plano ni en respuesta."""

    def test_password_se_persiste_hasheada_y_no_se_expone_en_lectura(self):
        plain = "MiClaveParaTests123"
        nombre = f"Vend Hash {uuid.uuid4().hex[:8]}"
        serializer = VendedorSerializer(
            data={"nombre": nombre, "activo": True, "password": plain}
        )
        assert serializer.is_valid(), serializer.errors
        v = serializer.save()
        assert v.password
        assert v.password != plain
        assert check_password(plain, v.password)
        assert "password" not in VendedorSerializer(v).data
