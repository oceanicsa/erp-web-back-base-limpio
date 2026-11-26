"""ensure_db_alias_connection sin cerrar dentro de atomic."""

from unittest.mock import MagicMock, patch

from ewoa.core.tenant_transaction import ensure_db_alias_connection


def test_ensure_db_alias_no_cierra_dentro_de_atomic():
    conn = MagicMock()
    conn.in_atomic_block = True
    conn.connection = object()
    conn.close_if_unusable_or_obsolete = MagicMock()
    conn.is_usable = MagicMock(return_value=False)
    conn.close = MagicMock()
    with patch("ewoa.core.tenant_transaction.connections") as mock_conns:
        mock_conns.__contains__.return_value = True
        mock_conns.__getitem__.return_value = conn
        ensure_db_alias_connection("empresa_1")
    conn.ensure_connection.assert_called_once()
    conn.close_if_unusable_or_obsolete.assert_not_called()
    conn.close.assert_not_called()
