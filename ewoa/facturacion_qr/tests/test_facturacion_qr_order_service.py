"""
Pedidos tienda virtual — FacturacionQrOrderService.
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_order_service import (
    FacturacionQrOrderService,
)
from ewoa.facturacion_qr.tests.conftest import _patch_linea_pedido
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos_qr.errors.errores_qr_order import (
    QrOrderProductError,
    QrOrderValidationError,
)


def _items_payload(producto_id: int):
    return [{"producto_id": producto_id, "cantidad": "1"}]


@pytest.mark.django_db
def test_create_order_modo_catalogo_rechaza(fqr_catalogo):
    with pytest.raises(FacturacionQrValidationError) as exc:
        FacturacionQrOrderService.create_order(
            fqr_catalogo.token,
            {"items": _items_payload(fqr_catalogo.producto_id)},
        )
    assert exc.value.detail["errors"][0]["code"] == "FQR_004"


@pytest.mark.django_db
def test_create_order_carrito_vacio(fqr_tienda):
    with pytest.raises(QrOrderValidationError):
        FacturacionQrOrderService.create_order(fqr_tienda.token, {"items": []})


@pytest.mark.django_db
def test_create_order_producto_no_publicado(fqr_tienda):
    config = FacturacionQrConfigService.get_or_create_config()
    config.todos_los_productos = False
    config.save(update_fields=["todos_los_productos"])
    with pytest.raises(QrOrderProductError):
        FacturacionQrOrderService.create_order(
            fqr_tienda.token,
            {"items": [{"producto_id": 999_999, "cantidad": "1"}]},
        )


@pytest.mark.django_db
def test_create_order_registra_documento(
    fqr_tienda, fqr_documento_abierto, monkeypatch
):
    _patch_linea_pedido(monkeypatch, fqr_documento_abierto)
    result = FacturacionQrOrderService.create_order(
        fqr_tienda.token,
        {"items": _items_payload(fqr_tienda.producto_id)},
    )
    doc_id = result["data"]["documento_id"]
    documento = Documento.objects.get(pk=doc_id)
    assert documento.qr_awaiting_payment is True
    assert documento.facturacion_qr_public_token == fqr_tienda.token
    assert "[FQR_TOKEN:" not in (documento.observaciones or "")
    assert result["data"]["items_count"] == 1


@pytest.mark.django_db
def test_create_order_idempotencia(fqr_tienda, fqr_documento_abierto, monkeypatch):
    _patch_linea_pedido(monkeypatch, fqr_documento_abierto)
    payload = {"items": _items_payload(fqr_tienda.producto_id)}
    first = FacturacionQrOrderService.create_order(fqr_tienda.token, payload)
    second = FacturacionQrOrderService.create_order(fqr_tienda.token, payload)
    assert first["data"]["documento_id"] == second["data"]["documento_id"]


@pytest.mark.django_db
def test_create_order_lista_cerrada_producto_publicado(
    fqr_tienda, fqr_documento_abierto, monkeypatch
):
    config = FacturacionQrConfigService.get_or_create_config()
    config.todos_los_productos = False
    config.save(update_fields=["todos_los_productos"])

    def _solo_publicado(_cls, producto_id: int) -> bool:
        return producto_id == fqr_tienda.producto_id

    monkeypatch.setattr(
        FacturacionQrOrderService,
        "_producto_publicado",
        classmethod(_solo_publicado),
    )
    _patch_linea_pedido(monkeypatch, fqr_documento_abierto)
    result = FacturacionQrOrderService.create_order(
        fqr_tienda.token,
        {"items": _items_payload(fqr_tienda.producto_id)},
    )
    assert result["data"]["documento_id"]


@pytest.mark.django_db
def test_create_order_varios_items_un_solo_documento(
    fqr_tienda, fqr_documento_abierto, monkeypatch
):
    payloads: list[dict] = []

    def _fake_validate(_cls, _line):
        return (fqr_tienda.producto_id, 1, 1, None)

    monkeypatch.setattr(
        FacturacionQrOrderService,
        "_validate_producto_line",
        classmethod(_fake_validate),
    )

    def _fake_create_item(_actor, payload):
        payloads.append(dict(payload))
        return {"data": {"id": fqr_documento_abierto.id}}

    monkeypatch.setattr(
        PosItemDocumentoService,
        "create_item_documento",
        _fake_create_item,
    )

    result = FacturacionQrOrderService.create_order(
        fqr_tienda.token,
        {
            "items": [
                {"producto_id": fqr_tienda.producto_id, "cantidad": "1"},
                {"producto_id": fqr_tienda.producto_id, "cantidad": "1"},
            ]
        },
    )
    assert len(payloads) == 2
    assert payloads[0].get("facturacion_qr_token") == fqr_tienda.token
    assert payloads[1].get("documento") == fqr_documento_abierto.id
    assert "facturacion_qr_token" not in payloads[1]
    assert result["data"]["items_count"] == 2
