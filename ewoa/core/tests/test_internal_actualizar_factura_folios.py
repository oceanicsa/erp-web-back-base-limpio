"""Tests API interna actualizar factura en inc_folio."""

from unittest.mock import MagicMock, patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-token-factura-folio")
def test_actualizar_factura_folios_rechaza_sin_token():
    client = APIClient()
    r = client.patch(
        "/api/internal/folios/actualizar-factura/",
        {
            "suscriptor_empresa_id": 1,
            "inc_folio_id": 10,
            "factura_venta": "FV-99",
        },
        format="json",
    )
    assert r.status_code == 403


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-token-factura-folio")
def test_actualizar_factura_folios_ok():
    client = APIClient()
    mock_qs = MagicMock()
    mock_qs.filter.return_value.update.return_value = 1

    with patch(
        "ewoa.core.views.internal_views.CompanyDbResolver.resolve_company_db",
        return_value="empresa_db",
    ), patch("ewoa.core.views.internal_views.IncFolio.objects") as mock_manager:
        mock_manager.using.return_value = mock_qs

        r = client.patch(
            "/api/internal/folios/actualizar-factura/",
            {
                "suscriptor_empresa_id": 33,
                "inc_folio_id": 7,
                "factura_venta": "FV-12345",
            },
            format="json",
            HTTP_X_ERP_SERVICE_TOKEN="test-token-factura-folio",
        )

    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["inc_folio_id"] == 7
    mock_qs.filter.assert_called_once_with(pk=7)
    mock_qs.filter.return_value.update.assert_called_once_with(factura_venta="FV-12345")
