"""
Pruebas unitarias para el modelo Ciudad.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ForeignKeyMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.common.models.pais import Ciudad
from ewoa.common.tests.factories import CiudadFactory, RegionFactory


@pytest.mark.django_db
class TestCiudad(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo Ciudad."""

    # Configuración para ModelTestMixin
    model_class = Ciudad
    expected_verbose_name = "ciudad"
    expected_verbose_name_plural = "ciudades"
    expected_ordering = ["descripcion"]

    # Configuración para ForeignKeyMixin
    foreign_key_field = "region"
    related_factory = RegionFactory
    related_name = None  # Ciudad no define related_name

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return CiudadFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion NO es único (no hay restricción de unicidad)."""
        # El modelo Ciudad no tiene restricción de unicidad en descripcion
        # Por lo tanto, se pueden crear múltiples ciudades con la misma descripción
        ciudad1 = CiudadFactory(descripcion="Ciudad Única")
        ciudad2 = CiudadFactory(descripcion="Ciudad Única")

        # Verificar que ambas ciudades se crearon exitosamente
        assert ciudad1.descripcion == "Ciudad Única"
        assert ciudad2.descripcion == "Ciudad Única"
        assert ciudad1.id != ciudad2.id

    @pytest.mark.field
    def test_region_required(self):
        """Prueba que region es requerido."""
        with pytest.raises(IntegrityError):
            Ciudad.objects.create(descripcion="Test Ciudad")

    @pytest.mark.field
    def test_region_on_delete_restrict(self):
        """Prueba que region tiene on_delete=RESTRICT."""
        Region = RegionFactory()
        ciudad = CiudadFactory(region=Region)

        # Intentar eliminar la Region debe fallar por RESTRICT
        with pytest.raises(Exception):  # ProtectedError o similar
            Region.delete()

    @pytest.mark.field
    def test_codigo_dane_optional(self):
        """Prueba que codigo_dane es opcional."""
        ciudad = CiudadFactory(codigo_dane=None)
        assert ciudad.codigo_dane is None

    @pytest.mark.field
    def test_codigo_dane_blank_allowed(self):
        """Prueba que codigo_dane puede estar en blanco."""
        ciudad = CiudadFactory(codigo_dane="")
        assert ciudad.codigo_dane == ""

    @pytest.mark.field
    def test_codigo_dane_max_length(self):
        """Prueba que codigo_dane respeta max_length."""
        max_length = Ciudad._meta.get_field("codigo_dane").max_length
        long_codigo = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            ciudad = Ciudad(
                descripcion="Test", region=RegionFactory(), codigo_dane=long_codigo
            )
            ciudad.full_clean()

    @pytest.mark.field
    def test_codigo_dane_max_length_valid(self):
        """Prueba que codigo_dane acepta longitud máxima válida."""
        max_length = Ciudad._meta.get_field("codigo_dane").max_length
        valid_codigo = "x" * max_length
        ciudad = Ciudad(
            descripcion="Test", region=RegionFactory(), codigo_dane=valid_codigo
        )
        ciudad.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_optional(self):
        """Prueba que faclatam_id es opcional."""
        ciudad = CiudadFactory(faclatam_id=None)
        assert ciudad.faclatam_id is None

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id tiene validador de valor mínimo."""
        with pytest.raises(ValidationError):
            ciudad = Ciudad(descripcion="Test", region=RegionFactory(), faclatam_id=0)
            ciudad.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id acepta valor mínimo válido."""
        ciudad = Ciudad(descripcion="Test", region=RegionFactory(), faclatam_id=1)
        ciudad.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id acepta valores positivos."""
        ciudad = CiudadFactory(faclatam_id=100)
        assert ciudad.faclatam_id == 100

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        ciudad = CiudadFactory(descripcion="Mi Ciudad")
        assert str(ciudad) == "Mi Ciudad"

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        ciudad = CiudadFactory(descripcion="Mi Ciudad")
        expected_repr = "Ciudad(descripcion=Mi Ciudad)"
        assert repr(ciudad) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        ciudad = CiudadFactory(descripcion="Mi Ciudad")
        assert ciudad.display_name == "Mi Ciudad"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert Ciudad._meta.app_label == "common"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert Ciudad._meta.db_table == "ttp_ciudad"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Ciudad._meta.verbose_name == "ciudad"
        assert Ciudad._meta.verbose_name_plural == "ciudades"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = Ciudad._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de descripcion
        descripcion_index = indexes[0]
        assert descripcion_index.fields == ["descripcion"]

    # ===== SOBRESCRITURA DE MIXIN FOREIGN KEY =====

    @pytest.mark.relationship
    def test_foreign_key_field_exists(self):
        """Prueba que el campo foreign key existe."""
        field = Ciudad._meta.get_field(self.foreign_key_field)
        assert field is not None

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente."""
        # Ciudad no define related_name, así que no podemos probarlo
        Region = self.related_factory()
        ciudad = CiudadFactory(**{self.foreign_key_field: Region})
        assert ciudad.region == Region


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def ciudad():
    """Fixture para crear una ciudad de prueba."""
    return CiudadFactory()


@pytest.fixture
def multiple_ciudades():
    """Fixture para crear múltiples ciudades."""
    return CiudadFactory.create_batch(5)


@pytest.fixture
def ciudad_con_Region():
    """Fixture para crear una ciudad con Region específica."""
    Region = RegionFactory(descripcion="Andalucía")
    return CiudadFactory(region=Region, descripcion="Sevilla")
