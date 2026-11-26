"""Tests índice catálogo buzón correo FC."""

from unittest.mock import patch

from ewoa.inventory.services.correo_factura_compra.catalog_sync import (
    resolve_empresa_id_catalogo,
)


@patch(
    "ewoa.inventory.services.correo_factura_compra.catalog_sync.get_current_db_name",
    return_value="empresa_42",
)
@patch(
    "ewoa.inventory.services.correo_factura_compra.catalog_sync.get_current_empresa",
    return_value=None,
)
def test_resolve_empresa_id_desde_db_name(_mock_emp, _mock_db):
    assert resolve_empresa_id_catalogo() == 42
