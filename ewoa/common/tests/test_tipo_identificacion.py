"""
Pruebas unitarias para el modelo TipoDeIdentificacion.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.common.models.tercero import TipoDeIdentificacion
from ewoa.common.tests.factories import TipoDeIdentificacionFactory


@pytest.mark.django_db
class TestTipoDeIdentificacion(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo TipoDeIdentificacion."""

    # Configuración para ModelTestMixin
    model_class = TipoDeIdentificacion
    expected_verbose_name = "tipo de identificación"
    expected_verbose_name_plural = "tipos de identificación"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return TipoDeIdentificacionFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        TipoDeIdentificacionFactory(descripcion="Tipo Único")

        with pytest.raises(IntegrityError):
            TipoDeIdentificacionFactory(descripcion="Tipo Único")

    @pytest.mark.field
    def test_codigo_dian_optional(self):
        """Prueba que codigo_dian es opcional."""
        tipo = TipoDeIdentificacionFactory(codigo_dian=None)
        assert tipo.codigo_dian is None

    @pytest.mark.field
    def test_codigo_dian_blank_allowed(self):
        """Prueba que codigo_dian puede estar en blanco."""
        tipo = TipoDeIdentificacionFactory(codigo_dian="")
        assert tipo.codigo_dian == ""

    @pytest.mark.field
    def test_codigo_dian_max_length(self):
        """Prueba que codigo_dian respeta max_length."""
        max_length = TipoDeIdentificacion._meta.get_field("codigo_dian").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            tipo = TipoDeIdentificacion(descripcion="Test", codigo_dian=long_codigo)
            tipo.full_clean()

    @pytest.mark.field
    def test_codigo_dian_max_length_valid(self):
        """Prueba que codigo_dian acepta longitud máxima válida."""
        max_length = TipoDeIdentificacion._meta.get_field("codigo_dian").max_length
        valid_codigo = "x" * max_length
        tipo = TipoDeIdentificacion(descripcion="Test", codigo_dian=valid_codigo)
        tipo.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_requiere_nombre_completo_default_true(self):
        """Prueba que requiere_nombre_completo tiene default True."""
        tipo = TipoDeIdentificacionFactory()
        assert tipo.requiere_nombre_completo is True

    @pytest.mark.field
    def test_requiere_nombre_completo_can_be_false(self):
        """Prueba que requiere_nombre_completo puede ser False."""
        tipo = TipoDeIdentificacionFactory(requiere_nombre_completo=False)
        assert tipo.requiere_nombre_completo is False

    @pytest.mark.field
    def test_requiere_nombre_completo_required(self):
        """Prueba que requiere_nombre_completo es requerido."""
        # Campo con default, no debería lanzar excepción
        tipo = TipoDeIdentificacion(descripcion="Test")
        tipo.full_clean()  # No debe lanzar excepción
        assert tipo.requiere_nombre_completo is True  # Default value

    @pytest.mark.field
    def test_reportar_direccion_default_true(self):
        """Prueba que reportar_direccion tiene default True."""
        tipo = TipoDeIdentificacionFactory()
        assert tipo.reportar_direccion is True

    @pytest.mark.field
    def test_reportar_direccion_can_be_false(self):
        """Prueba que reportar_direccion puede ser False."""
        tipo = TipoDeIdentificacionFactory(reportar_direccion=False)
        assert tipo.reportar_direccion is False

    @pytest.mark.field
    def test_reportar_direccion_required(self):
        """Prueba que reportar_direccion es requerido."""
        # Campo con default, no debería lanzar excepción
        tipo = TipoDeIdentificacion(descripcion="Test")
        tipo.full_clean()  # No debe lanzar excepción
        assert tipo.reportar_direccion is True  # Default value

    @pytest.mark.field
    def test_faclatam_id_optional(self):
        """Prueba que faclatam_id es opcional."""
        tipo = TipoDeIdentificacionFactory(faclatam_id=None)
        assert tipo.faclatam_id is None

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id tiene validador de valor mínimo."""
        with pytest.raises(ValidationError):
            tipo = TipoDeIdentificacion(descripcion="Test", faclatam_id=0)
            tipo.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id acepta valor mínimo válido."""
        tipo = TipoDeIdentificacion(descripcion="Test", faclatam_id=1)
        tipo.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id acepta valores positivos."""
        tipo = TipoDeIdentificacionFactory(faclatam_id=100)
        assert tipo.faclatam_id == 100

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        tipo = TipoDeIdentificacionFactory(descripcion="Cédula de Ciudadanía")
        assert str(tipo) == "Cédula de Ciudadanía"

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        tipo = TipoDeIdentificacionFactory(descripcion="Cédula de Ciudadanía")
        expected_repr = "TipoDeIdentificacion(descripcion=Cédula de Ciudadanía)"
        assert repr(tipo) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        tipo = TipoDeIdentificacionFactory(descripcion="Cédula de Ciudadanía")
        assert tipo.display_name == "Cédula de Ciudadanía"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert TipoDeIdentificacion._meta.app_label == "common"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert TipoDeIdentificacion._meta.db_table == "ttp_dian_tipo_identificacion"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert TipoDeIdentificacion._meta.verbose_name == "tipo de identificación"
        assert (
            TipoDeIdentificacion._meta.verbose_name_plural == "tipos de identificación"
        )

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = TipoDeIdentificacion._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de descripcion
        descripcion_index = indexes[0]
        assert descripcion_index.fields == ["descripcion"]


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def tipo_identificacion():
    """Fixture para crear un tipo de identificación de prueba."""
    return TipoDeIdentificacionFactory()


@pytest.fixture
def multiple_tipos_identificacion():
    """Fixture para crear múltiples tipos de identificación."""
    return TipoDeIdentificacionFactory.create_batch(5)


@pytest.fixture
def cedula_ciudadania():
    """Fixture para crear tipo Cédula de Ciudadanía."""
    return TipoDeIdentificacionFactory(
        descripcion="Cédula de Ciudadanía",
        codigo_dian="13",
        requiere_nombre_completo=True,
        reportar_direccion=True,
        faclatam_id=1,
    )


@pytest.fixture
def nit():
    """Fixture para crear tipo NIT."""
    return TipoDeIdentificacionFactory(
        descripcion="NIT",
        codigo_dian="31",
        requiere_nombre_completo=False,
        reportar_direccion=True,
        faclatam_id=2,
    )


@pytest.fixture
def tipo_sin_codigo_dian():
    """Fixture para crear un tipo sin código DIAN."""
    return TipoDeIdentificacionFactory(
        descripcion="Otro Documento",
        codigo_dian=None,
        faclatam_id=None,
    )


def test_queryset_listar_formulario_orden_codigo_dian(db):
    """listar_display_name: primero 31, 13, 12, 41; luego el resto."""
    from ewoa.common.services.tipo_identificacion_services import (
        TipoIdentificacionService,
    )

    TipoDeIdentificacionFactory(descripcion="Pasaporte", codigo_dian="41")
    TipoDeIdentificacionFactory(descripcion="Registro civil", codigo_dian="11")
    TipoDeIdentificacionFactory(descripcion="NIT", codigo_dian="31")
    TipoDeIdentificacionFactory(descripcion="Cédula", codigo_dian="13")
    TipoDeIdentificacionFactory(descripcion="Tarjeta ID", codigo_dian="12")

    codigos = list(
        TipoIdentificacionService.queryset_para_listar_formulario().values_list(
            "codigo_dian", flat=True
        )
    )
    assert codigos[:4] == ["31", "13", "12", "41"]
    assert "11" in codigos[4:]


def test_required_field_error_codigo_dian_solution_legible():
    from ewoa.common.errors.errores_tipo_identificacion import (
        TipoIdentificacionRequiredFieldError,
    )

    err = TipoIdentificacionRequiredFieldError("codigo_dian")
    error = err.detail["errors"][0]
    assert error["field"] == "codigo_dian"
    assert error["solution"] == (
        "Proporcione un valor válido para el campo codigo Dian"
    )


def test_validation_error_normalizes_error_detail():
    from rest_framework.exceptions import ErrorDetail

    from ewoa.common.errors.errores_tipo_identificacion import (
        TipoIdentificacionValidationError,
    )

    errors = {
        "faclatam_id": [
            ErrorDetail(
                string="El valor debe ser mayor o igual a 1.",
                code="min_value",
            )
        ]
    }
    err = TipoIdentificacionValidationError(errors)
    item = err.detail["errors"][0]
    assert item["field"] == "faclatam_id"
    assert "mayor o igual" in item["message"]
    assert item["code"] == "min_value"
    assert "ID Faclatam" in item["solution"]


def test_normalize_payload_faclatam_cero_a_none():
    from ewoa.common.services.tipo_identificacion_services import (
        TipoIdentificacionService,
    )

    data = {"faclatam_id": 0, "requiere_nombre_completo": ""}
    TipoIdentificacionService.normalize_payload(data)
    assert data["faclatam_id"] is None
    assert data["requiere_nombre_completo"] is False
