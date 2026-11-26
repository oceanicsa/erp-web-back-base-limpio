"""Tests resolución tenant PrintBridge."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ewoa.pos.services.print_bridge_tenant_resolver import (
    PrintBridgeTenantKeyError,
    bind_tenant_by_tenant_key,
    resolve_empresa_by_tenant_key,
)


@pytest.mark.django_db(databases=["default"])
def test_resolve_empresa_by_tenant_key_missing():
    assert resolve_empresa_by_tenant_key("NOEXISTE") is None


@pytest.mark.django_db(databases=["default"])
def test_bind_tenant_by_tenant_key_raises():
    with pytest.raises(PrintBridgeTenantKeyError):
        bind_tenant_by_tenant_key("INVALID")


@pytest.mark.django_db(databases=["default"])
@patch("ewoa.pos.services.print_bridge_tenant_resolver.PrintBridgeTenantKeyIndex")
@patch(
    "ewoa.pos.services.print_bridge_tenant_resolver.bind_tenant_context_for_empresa"
)
def test_bind_tenant_by_tenant_key_ok(mock_bind, mock_index_model):
    empresa = MagicMock()
    empresa.id = 12
    empresa.activo = True
    index = MagicMock()
    index.empresa = empresa
    qs = MagicMock()
    qs.select_related.return_value.filter.return_value.first.return_value = index
    mock_index_model.objects.using.return_value = qs

    result = bind_tenant_by_tenant_key("ABC123KEY")

    assert result is empresa
    mock_bind.assert_called_once_with(empresa)


@pytest.mark.django_db(databases=["default"])
@patch(
    "ewoa.pos.services.print_bridge_tenant_resolver.PrintBridgeEnrollCodeIndex"
)
@patch(
    "ewoa.pos.services.print_bridge_tenant_resolver.bind_tenant_context_for_empresa"
)
def test_bind_tenant_by_enroll_code_uses_index(mock_bind, mock_index_model):
    from ewoa.pos.services.print_bridge_tenant_resolver import (
        bind_tenant_by_enroll_code,
    )

    empresa = MagicMock()
    empresa.id = 246
    empresa.activo = True
    row = MagicMock()
    row.empresa = empresa
    qs = MagicMock()
    qs.select_related.return_value.filter.return_value.first.return_value = row
    mock_index_model.objects.using.return_value = qs

    result = bind_tenant_by_enroll_code("ABC123")

    assert result is empresa
    mock_bind.assert_called_once_with(empresa)
