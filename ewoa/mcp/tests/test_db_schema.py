"""Tests de compatibilidad de schema tenant."""

import pytest

from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.mcp.utils.db_schema import (
    campos_disponibles,
    filtrar_only,
    limpiar_cache_columnas,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _limpiar_cache():
    limpiar_cache_columnas()
    yield
    limpiar_cache_columnas()


def test_filtrar_only_incluye_columnas_base_forma_pago():
    campos = filtrar_only(FormaDePago, "default", ("id", "descripcion", "para_compras"))

    assert "id" in campos
    assert "descripcion" in campos
    assert "para_compras" in campos


def test_campos_disponibles_excluye_columnas_faltantes():
    disponibles = campos_disponibles(
        "default",
        FormaDePago._meta.db_table,
        ("id", "columna_inexistente_mcp"),
    )

    assert disponibles == ("id",)
