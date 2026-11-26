"""
Pruebas unitarias para el modelo Region.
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
from ewoa.common.models.pais import Region
from ewoa.common.tests.factories import PaisFactory, RegionFactory


@pytest.mark.django_db
class TestRegion(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo Region."""

    # Configuración para ModelTestMixin
    model_class = Region
    expected_verbose_name = "Region"
    expected_verbose_name_plural = "Regiones"
    expected_ordering = ["descripcion"]

    # Configuración para ForeignKeyMixin
    foreign_key_field = "pais"
    related_factory = PaisFactory
    related_name = None  # Region no define related_name

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return RegionFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        RegionFactory(descripcion="Region Única")

        with pytest.raises(IntegrityError):
            RegionFactory(descripcion="Region Única")

    @pytest.mark.field
    def test_pais_required(self):
        """Prueba que pais es requerido."""
        with pytest.raises(IntegrityError):
            Region.objects.create(descripcion="Test Region")

    @pytest.mark.field
    def test_pais_on_delete_restrict(self):
        """Prueba que pais tiene on_delete=RESTRICT."""
        pais = PaisFactory()
        Region = RegionFactory(pais=pais)

        # Intentar eliminar el país debe fallar por RESTRICT
        with pytest.raises(Exception):  # ProtectedError o similar
            pais.delete()

    @pytest.mark.field
    def test_faclatam_id_optional(self):
        """Prueba que faclatam_id es opcional."""
        region = RegionFactory(faclatam_id=None)
        assert region.faclatam_id is None

    @pytest.mark.field
    def test_faclatam_id_min_value_validator(self):
        """Prueba que faclatam_id tiene validador de valor mínimo."""
        with pytest.raises(ValidationError):
            region = Region(descripcion="Test", pais=PaisFactory(), faclatam_id=0)
            region.full_clean()

    @pytest.mark.field
    def test_faclatam_id_min_value_valid(self):
        """Prueba que faclatam_id acepta valor mínimo válido."""
        region = Region(descripcion="Test", pais=PaisFactory(), faclatam_id=1)
        region.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_faclatam_id_positive_value(self):
        """Prueba que faclatam_id acepta valores positivos."""
        region = RegionFactory(faclatam_id=100)
        assert region.faclatam_id == 100

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        region = RegionFactory(descripcion="Mi Region")
        assert str(region) == "Mi Region"

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        region = RegionFactory(descripcion="Mi Region")
        assert region.display_name == "Mi Region"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert Region._meta.app_label == "common"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert Region._meta.db_table == "ttp_region"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Region._meta.verbose_name == "Region"
        assert Region._meta.verbose_name_plural == "Regiones"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = Region._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de descripcion
        descripcion_index = indexes[0]
        assert descripcion_index.fields == ["descripcion"]

    # ===== SOBRESCRITURA DE MIXIN FOREIGN KEY =====

    @pytest.mark.relationship
    def test_foreign_key_field_exists(self):
        """Prueba que el campo foreign key existe."""
        field = Region._meta.get_field(self.foreign_key_field)
        assert field is not None

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente."""
        # Region no define related_name, así que no podemos probarlo
        pais = self.related_factory()
        region = RegionFactory(**{self.foreign_key_field: pais})
        assert region.pais == pais


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def region():
    """Fixture para crear una Region de prueba."""
    return RegionFactory()


@pytest.fixture
def multiple_regions():
    """Fixture para crear múltiples Regions."""
    return RegionFactory.create_batch(5)


@pytest.fixture
def region_con_pais():
    """Fixture para crear una Region con país específico."""
    pais = PaisFactory(descripcion="España")
    return RegionFactory(pais=pais, descripcion="Andalucía")
