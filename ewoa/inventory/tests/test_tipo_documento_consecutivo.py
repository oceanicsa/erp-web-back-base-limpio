"""
Pruebas unitarias para el modelo TipoDocumentoConsecutivo.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models.deletion import RestrictedError

from ewoa.common.mixins_tests import (
    ForeignKeyMixin,
    ModelTestMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    TipoDocumentoConsecutivoFactory,
    TipoDocumentoFactory,
)


@pytest.mark.django_db
class TestTipoDocumentoConsecutivo(
    ModelTestMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    UniqueTogetherMixin,
):
    """Pruebas para el modelo TipoDocumentoConsecutivo."""

    # Configuración para ModelTestMixin
    model_class = TipoDocumentoConsecutivo
    expected_verbose_name = "tipo de documento consecutivo"
    expected_verbose_name_plural = "tipos de documentos consecutivos"
    expected_ordering = ["tipo_documento"]

    # Configuración para ForeignKeyMixin
    foreign_key_field = "tipo_documento"
    related_factory = TipoDocumentoFactory
    related_name = None  # TipoDocumentoConsecutivo no define related_name

    # Configuración para UniqueTogetherMixin
    unique_together_fields = ["tipo_documento", "bodega"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return TipoDocumentoConsecutivoFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_tipo_documento_required(self):
        """Prueba que tipo_documento es requerido."""
        with pytest.raises(IntegrityError):
            TipoDocumentoConsecutivo.objects.create(
                bodega=BodegaFactory(), consecutivo=1
            )

    @pytest.mark.field
    def test_tipo_documento_on_delete_cascade(self):
        """Prueba que tipo_documento tiene on_delete=CASCADE."""
        tipo_documento = TipoDocumentoFactory()
        consecutivo = TipoDocumentoConsecutivoFactory(tipo_documento=tipo_documento)

        # Eliminar el tipo de documento debe eliminar el consecutivo
        tipo_documento.delete()
        assert not TipoDocumentoConsecutivo.objects.filter(id=consecutivo.id).exists()

    @pytest.mark.field
    def test_bodega_required(self):
        """Prueba que bodega es requerido."""
        with pytest.raises(IntegrityError):
            TipoDocumentoConsecutivo.objects.create(
                tipo_documento=TipoDocumentoFactory(), consecutivo=1
            )

    @pytest.mark.field
    def test_bodega_on_delete_restrict(self):
        """Prueba que bodega tiene on_delete=RESTRICT."""
        bodega = BodegaFactory()
        consecutivo = TipoDocumentoConsecutivoFactory(bodega=bodega)

        # Eliminar la bodega debe fallar por RESTRICT
        with pytest.raises(RestrictedError):
            bodega.delete()

        # El consecutivo debe seguir existiendo
        assert TipoDocumentoConsecutivo.objects.filter(id=consecutivo.id).exists()

    @pytest.mark.field
    def test_consecutivo_required(self):
        """Prueba que consecutivo es requerido."""
        # El campo consecutivo tiene default=0, así que no puede ser None
        # Pero podemos probar que no acepta valores negativos
        with pytest.raises(ValidationError):
            consecutivo = TipoDocumentoConsecutivo(
                tipo_documento=TipoDocumentoFactory(),
                bodega=BodegaFactory(),
                consecutivo=-1,
            )
            consecutivo.full_clean()

    @pytest.mark.field
    def test_consecutivo_default_zero(self):
        """Prueba que consecutivo tiene valor por defecto 0."""
        # Crear un consecutivo sin especificar el valor
        consecutivo = TipoDocumentoConsecutivoFactory()
        # El factory genera un valor aleatorio, así que vamos a crear uno manualmente
        consecutivo = TipoDocumentoConsecutivo.objects.create(
            tipo_documento=TipoDocumentoFactory(), bodega=BodegaFactory()
        )
        assert consecutivo.consecutivo == 0

    @pytest.mark.field
    def test_consecutivo_min_value_validator(self):
        """Prueba que consecutivo tiene validador de valor mínimo."""
        with pytest.raises(ValidationError):
            consecutivo = TipoDocumentoConsecutivo(
                tipo_documento=TipoDocumentoFactory(),
                bodega=BodegaFactory(),
                consecutivo=-1,
            )
            consecutivo.full_clean()

    @pytest.mark.field
    def test_consecutivo_min_value_valid(self):
        """Prueba que consecutivo acepta valor mínimo válido."""
        consecutivo = TipoDocumentoConsecutivo(
            tipo_documento=TipoDocumentoFactory(),
            bodega=BodegaFactory(),
            consecutivo=0,
        )
        consecutivo.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_consecutivo_positive_value(self):
        """Prueba que consecutivo acepta valores positivos."""
        consecutivo = TipoDocumentoConsecutivoFactory(consecutivo=100)
        assert consecutivo.consecutivo == 100

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        tipo_documento = TipoDocumentoFactory(codigo="FAC", descripcion="Factura")
        bodega = BodegaFactory(descripcion="Bodega Principal")
        consecutivo = TipoDocumentoConsecutivoFactory(
            tipo_documento=tipo_documento, bodega=bodega
        )
        expected = f"{tipo_documento} - {bodega}"
        assert str(consecutivo) == expected

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()
        consecutivo = TipoDocumentoConsecutivoFactory(
            tipo_documento=tipo_documento, bodega=bodega
        )
        expected = f"TipoDocumentoConsecutivo(tipo_documento={tipo_documento}, bodega={bodega})"
        assert repr(consecutivo) == expected

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()
        consecutivo = TipoDocumentoConsecutivoFactory(
            tipo_documento=tipo_documento, bodega=bodega
        )
        expected = f"{tipo_documento} - {bodega}"
        assert consecutivo.display_name == expected

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert TipoDocumentoConsecutivo._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert (
            TipoDocumentoConsecutivo._meta.db_table == "inp_tipo_documento_consecutivo"
        )

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert (
            TipoDocumentoConsecutivo._meta.verbose_name
            == "tipo de documento consecutivo"
        )
        assert (
            TipoDocumentoConsecutivo._meta.verbose_name_plural
            == "tipos de documentos consecutivos"
        )

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = TipoDocumentoConsecutivo._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de tipo_documento
        tipo_doc_index = indexes[0]
        assert tipo_doc_index.fields == ["tipo_documento"]

    # ===== SOBRESCRITURA DE MIXIN FOREIGN KEY =====

    @pytest.mark.relationship
    def test_foreign_key_field_exists(self):
        """Prueba que el campo foreign key existe."""
        field = TipoDocumentoConsecutivo._meta.get_field(self.foreign_key_field)
        assert field is not None

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente."""
        # TipoDocumentoConsecutivo no define related_name, así que no podemos probarlo
        tipo_documento = self.related_factory()
        consecutivo = TipoDocumentoConsecutivoFactory(
            **{self.foreign_key_field: tipo_documento}
        )
        assert consecutivo.tipo_documento == tipo_documento

    # ===== SOBRESCRITURA DE MIXIN UNIQUE TOGETHER =====

    @pytest.mark.relationship
    def test_unique_together_constraint(self):
        """Prueba que la restricción unique_together funciona correctamente."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()

        # Crear el primer consecutivo
        TipoDocumentoConsecutivoFactory(tipo_documento=tipo_documento, bodega=bodega)

        # Intentar crear otro con la misma combinación debe fallar
        with pytest.raises(IntegrityError):
            TipoDocumentoConsecutivoFactory(
                tipo_documento=tipo_documento, bodega=bodega
            )


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def tipo_documento_consecutivo():
    """Fixture para crear un TipoDocumentoConsecutivo de prueba."""
    return TipoDocumentoConsecutivoFactory()


@pytest.fixture
def multiple_tipo_documento_consecutivos():
    """Fixture para crear múltiples TipoDocumentoConsecutivos."""
    return TipoDocumentoConsecutivoFactory.create_batch(5)


@pytest.fixture
def tipo_documento_consecutivo_con_datos():
    """Fixture para crear un TipoDocumentoConsecutivo con datos específicos."""
    tipo_documento = TipoDocumentoFactory(codigo="FAC", descripcion="Factura")
    bodega = BodegaFactory(descripcion="Bodega Principal")
    return TipoDocumentoConsecutivoFactory(
        tipo_documento=tipo_documento, bodega=bodega, consecutivo=100
    )
