"""Tests — parametrización de widgets del dashboard por empresa."""

import pytest
from rest_framework.test import APIClient

from ewoa.common.constants.dashboard_widgets import DashboardWidgetCodigo
from ewoa.common.errors.errores_parametrizacion_dashboard import (
    ParametrizacionDashboardCodigoInvalidoError,
    ParametrizacionDashboardPermissionError,
)
from ewoa.common.models.parametrizacion_dashboard import ParametrizacionDashboard
from ewoa.common.services.parametrizacion_dashboard_service import (
    ParametrizacionDashboardService,
)

URL = "/api/general/parametrizacion-dashboard/"


@pytest.mark.django_db
class TestParametrizacionDashboardService:
    def test_sin_registros_todos_visibles(self):
        mapa = ParametrizacionDashboardService.obtener_mapa_visibilidad()
        assert mapa[DashboardWidgetCodigo.VALOR_STOCK] is True
        assert ParametrizacionDashboard.objects.count() == 0

    def test_ocultar_widget_crea_registro(self, admin):
        mapa = ParametrizacionDashboardService.establecer_visibilidad(
            user=admin,
            codigo=DashboardWidgetCodigo.VALOR_STOCK,
            visualizar=False,
        )
        assert mapa[DashboardWidgetCodigo.VALOR_STOCK] is False
        registro = ParametrizacionDashboard.objects.get(
            codigo=DashboardWidgetCodigo.VALOR_STOCK
        )
        assert registro.visualizar is False

    def test_mostrar_widget_elimina_registro(self, admin):
        ParametrizacionDashboard.objects.create(
            codigo=DashboardWidgetCodigo.VALOR_STOCK,
            visualizar=False,
        )
        mapa = ParametrizacionDashboardService.establecer_visibilidad(
            user=admin,
            codigo=DashboardWidgetCodigo.VALOR_STOCK,
            visualizar=True,
        )
        assert mapa[DashboardWidgetCodigo.VALOR_STOCK] is True
        assert not ParametrizacionDashboard.objects.filter(
            codigo=DashboardWidgetCodigo.VALOR_STOCK
        ).exists()

    def test_codigo_invalido_lanza_error(self, admin):
        with pytest.raises(ParametrizacionDashboardCodigoInvalidoError):
            ParametrizacionDashboardService.establecer_visibilidad(
                user=admin,
                codigo="widget_inexistente",
                visualizar=False,
            )

    def test_usuario_sin_permiso_no_puede_configurar(self, user):
        with pytest.raises(ParametrizacionDashboardPermissionError):
            ParametrizacionDashboardService.establecer_visibilidad(
                user=user,
                codigo=DashboardWidgetCodigo.VALOR_STOCK,
                visualizar=False,
            )


@pytest.mark.django_db
class TestParametrizacionDashboardAPI:
    def test_get_lista_widgets(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL)
        assert response.status_code == 200
        data = response.data["data"]
        assert "mapa" in data
        assert data["mapa"][DashboardWidgetCodigo.VALOR_STOCK] is True
        codigos = [w["codigo"] for w in data["widgets"]]
        assert DashboardWidgetCodigo.VALOR_STOCK in codigos

    def test_patch_ocultar_y_mostrar(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        ocultar = api_client.patch(
            URL,
            {"codigo": DashboardWidgetCodigo.VALOR_STOCK, "visualizar": False},
            format="json",
        )
        assert ocultar.status_code == 200
        assert ocultar.data["data"]["mapa"][DashboardWidgetCodigo.VALOR_STOCK] is False

        mostrar = api_client.patch(
            URL,
            {"codigo": DashboardWidgetCodigo.VALOR_STOCK, "visualizar": True},
            format="json",
        )
        assert mostrar.status_code == 200
        assert mostrar.data["data"]["mapa"][DashboardWidgetCodigo.VALOR_STOCK] is True

    def test_patch_usuario_estandar_prohibido(self, api_client, user):
        api_client.force_authenticate(user=user)
        response = api_client.patch(
            URL,
            {"codigo": DashboardWidgetCodigo.VALOR_STOCK, "visualizar": False},
            format="json",
        )
        assert response.status_code == 403
        assert response.data["errors"][0]["code"] == "PARDASH_001"
