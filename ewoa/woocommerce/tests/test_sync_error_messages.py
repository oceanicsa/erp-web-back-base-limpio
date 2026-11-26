"""Tests de mensajes legibles para logs WooCommerce."""

from ewoa.woocommerce.utils.sync_error_messages import humanize_sync_error


def test_tercero_descripcion_duplicada():
    raw = (
        'duplicate key value violates unique constraint "common_tercero_descripcion_key"\n'
        "DETAIL:  Key (descripcion)=(Martinez Jhon) already exists.\n"
    )
    msg = humanize_sync_error(raw)
    assert "Martinez Jhon" in msg
    assert "tercero" in msg.lower()
    assert "duplicate key" not in msg.lower()


def test_mensaje_ya_legible_no_se_altera():
    friendly = "No se pudo determinar el tercero del pedido"
    assert humanize_sync_error(friendly) == friendly
