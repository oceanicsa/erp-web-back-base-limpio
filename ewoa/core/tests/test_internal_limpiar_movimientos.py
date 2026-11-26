"""Pruebas API interna — limpieza masiva de movimientos."""

from datetime import date
from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

TOKEN = "test-token-limpiar-movimientos"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def empresa(db):
    return SuscriptorEmpresaFactory()


@pytest.mark.django_db
class TestInternalLimpiarMovimientosAPI:
    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_preview_rechaza_sin_token(self, api_client, empresa):
        r = api_client.get(
            f"/api/internal/empresas/{empresa.id}/limpiar-movimientos/preview/"
        )
        assert r.status_code == 403

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_preview_ok_sin_movimientos(self, api_client, empresa):
        with patch(
            "ewoa.core.services.limpiar_movimientos_empresa_service.CompanyDbResolver.resolve_company_db",
            return_value="default",
        ):
            r = api_client.get(
                f"/api/internal/empresas/{empresa.id}/limpiar-movimientos/preview/",
                HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
            )
        assert r.status_code == 200
        assert r.json()["tiene_movimientos"] is False

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_ejecutar_rechaza_sin_token(self, api_client, empresa):
        r = api_client.post(f"/api/internal/empresas/{empresa.id}/limpiar-movimientos/")
        assert r.status_code == 403

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_ejecutar_sin_movimientos_respuesta_amigable(self, api_client, empresa):
        with patch(
            "ewoa.core.services.limpiar_movimientos_empresa_service.CompanyDbResolver.resolve_company_db",
            return_value="default",
        ):
            r = api_client.post(
                f"/api/internal/empresas/{empresa.id}/limpiar-movimientos/",
                HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
            )
        assert r.status_code == 400
        body = r.json()
        assert body["errors"][0]["code"] == "LIMPMOV_004"

    @override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
    def test_ejecutar_ok(self, api_client, empresa):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            fecha=date(2026, 4, 5),
        )
        with patch(
            "ewoa.core.services.limpiar_movimientos_empresa_service.CompanyDbResolver.resolve_company_db",
            return_value="default",
        ):
            r = api_client.post(
                f"/api/internal/empresas/{empresa.id}/limpiar-movimientos/",
                HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
            )
        assert r.status_code == 200
        assert "completada correctamente" in r.json()["message"]
