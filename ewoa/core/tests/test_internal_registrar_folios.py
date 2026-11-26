"""Tests registrar folios interno: audit sin actor cross-tenant."""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-token-registrar-folios")
def test_registrar_folios_ok_con_actor_stale_en_threadlocal():
    """
    Simula actor de otra empresa en threadlocal; el create no debe fallar por FK audit.
    """
    from ewoa.audit.middleware import threadlocal as audit_threadlocal

    User = get_user_model()
    stale_user = MagicMock(spec=User)
    stale_user.pk = 6639
    stale_user.is_authenticated = True
    stale_user._wrapped = stale_user
    stale_user.empresa_id = 384

    audit_threadlocal.auditlog = {
        "signal_duid": "stale",
        "remote_addr": "127.0.0.1",
        "user": stale_user,
    }

    client = APIClient()
    mock_inc = MagicMock()
    mock_inc.id = 99

    with patch(
        "ewoa.core.views.internal_views.CompanyDbResolver.resolve_company_db",
        return_value="empresa_tenant_db",
    ), patch(
        "ewoa.core.views.internal_views.IncFolio.objects"
    ) as mock_manager:
        mock_using = mock_manager.using.return_value
        mock_using.create.return_value = mock_inc

        r = client.post(
            "/api/internal/folios/registrar/",
            {
                "suscriptor_empresa_id": 246,
                "fecha": date.today().isoformat(),
                "folios_adquiridos": 1000,
                "factura_venta": "FOLIOS INICIALES",
                "observaciones": "test",
            },
            format="json",
            HTTP_X_ERP_SERVICE_TOKEN="test-token-registrar-folios",
        )

    assert r.status_code == 201
    assert r.json()["inc_folio_id"] == 99
    mock_manager.using.assert_called_with("empresa_tenant_db")
    mock_using.create.assert_called_once()
