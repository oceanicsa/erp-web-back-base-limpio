"""Suscripción add-on en auth PrintBridge agente."""

from unittest.mock import MagicMock, patch

import pytest
from rest_framework.exceptions import ValidationError

from ewoa.pos.services import print_bridge_auth as auth


@pytest.mark.django_db
@patch(
    "ewoa.core.services.impresion_directa_admin_service."
    "empresa_tiene_impresion_directa_admin",
    return_value=False,
)
@patch(
    "ewoa.pos.services.print_bridge_auth._empresa_id_en_contexto_tenant",
    return_value=99,
)
def test_get_agent_rechaza_si_addon_no_vigente(_mock_eid, _mock_admin):
    with pytest.raises(ValidationError) as exc:
        auth.get_agent_from_access_token("dummy")
    assert bool(exc.value.detail.get("is_plan_error"))


@pytest.mark.django_db
@patch(
    "ewoa.core.services.impresion_directa_admin_service."
    "empresa_tiene_impresion_directa_admin",
    return_value=True,
)
@patch("ewoa.pos.services.print_bridge_auth.tenant_bridge_key", return_value="tk")
@patch("ewoa.pos.services.print_bridge_auth.jwt.encode", return_value="access")
def test_issue_tokens_sin_refresh_expires_in(mock_jwt, mock_tk, _mock_admin):
    agente = MagicMock()
    agente.agent_uuid = "00000000-0000-0000-0000-000000000001"
    agente.bodega_id = None
    data = auth._issue_tokens(agente)  # noqa: SLF001
    assert "refresh_expires_in" not in data
    assert data["access_token"] == "access"
    mock_jwt.assert_called_once()
