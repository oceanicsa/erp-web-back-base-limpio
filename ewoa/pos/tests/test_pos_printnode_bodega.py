"""Resolución de bodega para impresión PrintNode (sin BD)."""

from unittest.mock import MagicMock

from ewoa.pos.services.pos_printnode_bodega import resolver_bodega_id_desde_documento


def _documento_sin_mesa(**kwargs):
    documento = MagicMock()
    documento.mesa = None
    documento.pk = kwargs.get("pk", 1)
    documento.prefijo = kwargs.get("prefijo", ".")
    return documento


def test_resolver_bodega_con_mesa_prioriza_mesa_sobre_items():
    """POS Touch: misma regla que antes (bodega vía mesa)."""
    documento = MagicMock()
    bodega_mesa = MagicMock()
    bodega_mesa.id = 10
    seccion_bodega = MagicMock()
    seccion_bodega.bodega = bodega_mesa
    documento.mesa = MagicMock()
    documento.mesa.seccion_bodega = seccion_bodega

    assert resolver_bodega_id_desde_documento(documento) == 10
    documento.documentos_items.order_by.assert_not_called()


def test_resolver_bodega_sin_mesa_usa_bodega_del_primer_item():
    documento = _documento_sin_mesa()
    item = MagicMock()
    item.bodega_id = 5
    cadena_items = documento.documentos_items.order_by.return_value
    cadena_items.select_related.return_value.first.return_value = item

    assert resolver_bodega_id_desde_documento(documento) == 5


def test_resolver_bodega_sin_mesa_ni_items_usa_prefijo_bodega(monkeypatch):
    documento = _documento_sin_mesa(prefijo="Z9")
    cadena_items = documento.documentos_items.order_by.return_value
    cadena_items.select_related.return_value.first.return_value = None

    bodega = MagicMock()
    bodega.id = 99
    filtro = MagicMock()
    filtro.first.return_value = bodega
    monkeypatch.setattr(
        "ewoa.pos.services.pos_printnode_bodega.Bodega.objects.filter",
        lambda *args, **kwargs: filtro,
    )

    assert resolver_bodega_id_desde_documento(documento) == 99
