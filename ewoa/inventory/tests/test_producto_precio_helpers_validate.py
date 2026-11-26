"""Validación de precios en alta de producto (strings tipo OceanicIA / Nefer)."""

import pytest

from ewoa.inventory.services.producto_precio_helpers import ProductoPrecioHelpers


def test_validate_precios_acepta_precio_como_string():
    ProductoPrecioHelpers.validate_precios(
        [{"numero_precio": 1, "precio": "4500"}]
    )


def test_validate_precios_acepta_numero_precio_como_string():
    ProductoPrecioHelpers.validate_precios(
        [{"numero_precio": "1", "precio": "4500.50"}]
    )


def test_validate_precios_rechaza_precio_no_numerico():
    from ewoa.inventory.errors.errores_producto import ProductoPrecioValidationError

    with pytest.raises(ProductoPrecioValidationError):
        ProductoPrecioHelpers.validate_precios(
            [{"numero_precio": 1, "precio": "abc"}]
        )
