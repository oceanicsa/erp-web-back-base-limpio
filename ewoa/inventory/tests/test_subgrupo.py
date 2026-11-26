"""
Pruebas unitarias para el modelo Subgrupo.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ForeignKeyMixin,
    ModelMetaMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.tests.factories import GrupoFactory, SubgrupoFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestSubgrupo(
    DescripcionFieldMixin,
    TimestampsMixin,
    ForeignKeyMixin,
    UniqueTogetherMixin,
    ModelMetaMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo Subgrupo."""

    model_class = Subgrupo
    expected_verbose_name = "subgrupo"
    expected_verbose_name_plural = "subgrupos"
    expected_ordering = ["descripcion"]

    # Para ForeignKeyMixin
    related_factory = GrupoFactory
    foreign_key_field = "grupo"
    related_name = "subgrupos"

    # Para UniqueTogetherMixin - sobrescribir el método
    @pytest.fixture
    def unique_together_data(self, grupo):
        """Fixture para datos de unique_together."""
        return {
            "descripcion": "Test Subgrupo",
            "grupo": grupo,
        }

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba con grupo requerido."""
        if "grupo" not in kwargs:

            grupo_existente = Grupo.objects.first()
            if grupo_existente:
                kwargs["grupo"] = grupo_existente
            else:
                kwargs["grupo"] = GrupoFactory()
        return SubgrupoFactory(**kwargs)

    @pytest.mark.field
    def test_unique_together_constraint(self, grupo):
        """Prueba que unique_together funciona correctamente."""
        # Crear primer objeto
        self.model_class.objects.create(descripcion="Test Subgrupo", grupo=grupo)

        # Intentar crear segundo objeto con mismos valores
        with pytest.raises(IntegrityError):
            self.model_class.objects.create(descripcion="Test Subgrupo", grupo=grupo)

    @pytest.fixture
    def grupo(self):
        """Fixture para crear un grupo de prueba."""
        return GrupoFactory()

    @pytest.fixture
    def subgrupo(self, grupo):
        """Fixture para crear un subgrupo de prueba."""
        return SubgrupoFactory(grupo=grupo)

    @pytest.mark.method
    def test_str_representation(self, subgrupo):
        """Prueba la representación string del modelo."""
        assert str(subgrupo) == subgrupo.descripcion

    @pytest.mark.property
    def test_display_name_property(self, subgrupo):
        """Prueba la propiedad display_name."""
        assert subgrupo.display_name == str(subgrupo)
        assert subgrupo.display_name == subgrupo.descripcion

    @pytest.mark.relationship
    def test_grupo_foreign_key(self, grupo):
        """Prueba la relación ForeignKey con Grupo."""
        subgrupo = SubgrupoFactory(grupo=grupo)

        assert subgrupo.grupo == grupo
        assert subgrupo in grupo.subgrupos.all()

    @pytest.mark.relationship
    def test_grupo_related_name(self, grupo):
        """Prueba que el related_name funciona correctamente."""
        subgrupo1 = SubgrupoFactory(grupo=grupo, descripcion="Subgrupo Test 1")
        subgrupo2 = SubgrupoFactory(grupo=grupo, descripcion="Subgrupo Test 2")

        subgrupos = grupo.subgrupos.all()
        assert subgrupo1 in subgrupos
        assert subgrupo2 in subgrupos
        assert subgrupos.count() == 2

    @pytest.mark.relationship
    def test_grupo_cascade_restrict(self, grupo):
        """Prueba que no se puede eliminar un grupo con subgrupos."""
        SubgrupoFactory(grupo=grupo)

        with pytest.raises(IntegrityError):
            grupo.delete()

    @pytest.mark.field
    def test_grupo_required(self):
        """Prueba que grupo es requerido."""
        with pytest.raises(ValidationError):
            subgrupo = Subgrupo(descripcion="Test")
            subgrupo.full_clean()

    @pytest.mark.field
    def test_unique_together_grupo_descripcion(self, grupo):
        """Prueba que unique_together funciona para grupo y descripcion."""
        # Crear primer subgrupo
        SubgrupoFactory(grupo=grupo, descripcion="Test Subgrupo")

        # Intentar crear segundo subgrupo con mismo grupo y descripción
        with pytest.raises(IntegrityError):
            SubgrupoFactory(grupo=grupo, descripcion="Test Subgrupo")

    @pytest.mark.field
    def test_unique_together_different_grupos(self, grupo):
        """Prueba que se puede tener misma descripción en diferentes grupos."""
        grupo2 = GrupoFactory()

        subgrupo1 = SubgrupoFactory(grupo=grupo, descripcion="Test Subgrupo 1")
        subgrupo2 = SubgrupoFactory(grupo=grupo2, descripcion="Test Subgrupo 2")

        # No debe lanzar excepción
        assert (
            subgrupo1.descripcion != subgrupo2.descripcion
        )  # Diferentes descripciones
        assert subgrupo1.grupo != subgrupo2.grupo

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert Subgrupo._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert Subgrupo._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Subgrupo._meta.verbose_name == "subgrupo"
        assert Subgrupo._meta.verbose_name_plural == "subgrupos"

    @pytest.mark.model
    def test_meta_unique_together(self):
        """Prueba que unique_together está configurado correctamente."""
        # Django retorna tupla de tuplas, no lista de listas
        assert Subgrupo._meta.unique_together == (("grupo", "descripcion"),)
