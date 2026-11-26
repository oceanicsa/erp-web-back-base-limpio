"""
Pruebas unitarias para el modelo CentroDeCosto.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.tests.factories import CentroDeCostoFactory


@pytest.mark.django_db
class TestCentroDeCosto(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ActivoFieldMixin,
):
    """Pruebas para el modelo CentroDeCosto."""

    # Configuración para ModelTestMixin
    model_class = CentroDeCosto
    expected_verbose_name = "centro de costos"
    expected_verbose_name_plural = "centros de costos"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return CentroDeCostoFactory(**kwargs)

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        CentroDeCostoFactory(descripcion="Centro Único")

        with pytest.raises(IntegrityError):
            CentroDeCostoFactory(descripcion="Centro Único")

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        centro = CentroDeCostoFactory(descripcion="Mi Centro de Costo")
        assert str(centro) == "Mi Centro de Costo"

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        centro = CentroDeCostoFactory(descripcion="Mi Centro de Costo")
        assert centro.display_name == "Mi Centro de Costo"

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert CentroDeCosto._meta.app_label == "common"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert CentroDeCosto._meta.db_table == "ttp_centro_de_costo"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert CentroDeCosto._meta.verbose_name == "centro de costos"
        assert CentroDeCosto._meta.verbose_name_plural == "centros de costos"


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def centro_costo():
    """Fixture para crear un centro de costo de prueba."""
    return CentroDeCostoFactory()


@pytest.fixture
def multiple_centros_costo():
    """Fixture para crear múltiples centros de costo."""
    return CentroDeCostoFactory.create_batch(5)


@pytest.mark.django_db
class TestCentroDeCostoSearchDisplayName:
    """Búsqueda autocomplete excluye centros inactivos por defecto."""

    URL = "/api/general/centro-de-costo/search_display_name/"

    def test_search_display_name_excluye_inactivos(self, api_client, admin):
        activo = CentroDeCostoFactory(
            descripcion="Centro Activo Busqueda",
            activo=True,
        )
        CentroDeCostoFactory(
            descripcion="Centro Inactivo Busqueda",
            activo=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(self.URL, {"search": "Busqueda"})

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert activo.id in ids
        assert len(ids) == 1

    def test_search_display_name_permite_inactivos_con_flag(self, api_client, admin):
        inactivo = CentroDeCostoFactory(
            descripcion="Centro Inactivo Flag",
            activo=False,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            self.URL,
            {"search": "Inactivo Flag", "include_inactivos": "true"},
        )

        assert response.status_code == 200
        ids = {item["value"] for item in response.data}
        assert inactivo.id in ids
