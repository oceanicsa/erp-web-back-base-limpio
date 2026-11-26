"""Tests — líneas pendientes de homologación en FC por correo."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service import (
    FacturaDesdeCorreoService,
)
from ewoa.inventory.services.factura_homologacion_service import (
    ESTADO_SIN_HOMOLOGAR,
    TIPO_LINEA_GASTO,
    TIPO_LINEA_PRODUCTO,
)
from ewoa.inventory.services.factura_lectura_ia_service import (
    FacturaLecturaResultado,
    ItemLecturaResultado,
)

pytestmark = pytest.mark.django_db


def _item_pendiente(**kwargs) -> ItemLecturaResultado:
    defaults = {
        "descripcion_factura": "Google AI Pro (5 TB)",
        "cantidad": Decimal("1"),
        "valor_unitario": Decimal("79000"),
        "impuesto_porcentaje": Decimal("0"),
        "codigo_proveedor": None,
        "estado_homologacion": ESTADO_SIN_HOMOLOGAR,
        "tipo_linea": TIPO_LINEA_GASTO,
        "producto_id": None,
        "producto_codigo": None,
        "producto_nombre_erp": None,
        "gasto_id": None,
        "gasto_codigo": None,
        "gasto_nombre": None,
    }
    defaults.update(kwargs)
    return ItemLecturaResultado(**defaults)


def test_observacion_item_correo_sin_homologar():
    item = _item_pendiente(codigo_proveedor="G1")
    texto = FacturaDesdeCorreoService._observacion_item_correo(item, sin_homologar=True)
    assert texto == "CORREO|SIN_HOMOLOGAR|COD:G1|Google AI Pro (5 TB)"


@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.GastoDocumentoService.adicionar"
)
@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.CorreoFacturaCatalogoPendienteService.resolver_gasto_pendiente"
)
@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.DocumentoDesdeXmlService._resolver_bodega_para_items"
)
def test_crear_lineas_gasto_pendiente_cuando_todos_son_gasto(
    mock_bodega, mock_gasto, mock_adicionar
):
    mock_bodega.return_value = MagicMock(id=1)
    gasto = MagicMock(id=99)
    mock_gasto.return_value = gasto
    documento = MagicMock()
    documento.id = 1
    documento.modo_detalle = 1
    documento.documentos_items.exists.return_value = False

    resultado = FacturaLecturaResultado(
        encabezado=MagicMock(),
        items=[_item_pendiente()],
        advertencias=[],
        cupo=MagicMock(),
    )

    FacturaDesdeCorreoService._crear_lineas(MagicMock(), documento, resultado)

    mock_adicionar.assert_called_once()
    payload = mock_adicionar.call_args[0][1]
    assert payload["gasto_id"] == 99
    assert "Google AI Pro" in payload["observacion"]
    assert payload["observacion"].startswith("CORREO|SIN_HOMOLOGAR")


@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.DocumentoItemService.crear_item"
)
@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.DocumentoDesdeXmlService._resolver_bodega_para_items"
)
@patch(
    "ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service.CorreoFacturaCatalogoPendienteService.resolver_producto_pendiente"
)
def test_crear_lineas_producto_pendiente_cuando_mezcla_tipos(
    mock_producto, mock_bodega, mock_crear_item
):
    bodega = MagicMock(id=5)
    mock_bodega.return_value = bodega
    producto = MagicMock(id=88)
    mock_producto.return_value = producto

    documento = MagicMock()
    documento.id = 2
    documento.modo_detalle = 1
    documento.documentos_items.exists.return_value = False

    resultado = FacturaLecturaResultado(
        encabezado=MagicMock(),
        items=[
            _item_pendiente(tipo_linea=TIPO_LINEA_GASTO),
            _item_pendiente(
                descripcion_factura="Tornillo 1/2",
                tipo_linea=TIPO_LINEA_PRODUCTO,
            ),
        ],
        advertencias=[],
        cupo=MagicMock(),
    )

    FacturaDesdeCorreoService._crear_lineas(MagicMock(), documento, resultado)

    assert mock_crear_item.call_count == 2
    payloads = [c[0][1].initial_data for c in mock_crear_item.call_args_list]
    tornillo = next(p for p in payloads if "Tornillo" in (p.get("observaciones") or ""))
    assert tornillo["producto"] == 88
    assert "SIN_HOMOLOGAR" in tornillo["observaciones"]
