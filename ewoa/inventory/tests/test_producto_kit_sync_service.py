"""Tests unitarios de KitComponenteService.sync_componentes_kit."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.errors.errores_producto_kit import KitComponenteValidationError
from ewoa.inventory.services.producto_kit_services import KitComponenteService


@pytest.mark.django_db
@patch("ewoa.inventory.services.producto_kit_services.KitComponente")
@patch("ewoa.inventory.services.producto_kit_services.Producto")
@patch.object(KitComponenteService, "validate_permissions")
def test_sync_componentes_kit_no_op_si_producto_no_es_kit(
    _mock_permissions, mock_producto, mock_kit
):
    producto = MagicMock()
    producto.id = 10
    producto.descripcion = "Producto normal"
    producto.es_kit = False
    mock_producto.objects.get.return_value = producto
    mock_kit.objects.filter.return_value.delete.return_value = (1, {})

    result = KitComponenteService.sync_componentes_kit(MagicMock(), 10, [])

    assert "no es kit" in result["message"].lower()
    assert result["data"]["resumen"]["eliminados"] == 1
    mock_kit.objects.filter.assert_called_once_with(producto_kit_id=10)


@pytest.mark.django_db
@patch("ewoa.inventory.services.producto_kit_services.KitComponente")
@patch("ewoa.inventory.services.producto_kit_services.Producto")
@patch.object(KitComponenteService, "validate_permissions")
def test_sync_componentes_kit_rechaza_kit_inactivo(
    _mock_permissions, mock_producto, _mock_kit
):
    producto = MagicMock()
    producto.es_kit = True
    producto.activo = False
    mock_producto.objects.get.return_value = producto

    with pytest.raises(KitComponenteValidationError) as exc:
        KitComponenteService.sync_componentes_kit(
            MagicMock(),
            5,
            [{"producto_componente": 1, "cantidad": 1}],
        )

    assert exc.value.detail["errors"][0]["message"] == "El kit no está activo"
