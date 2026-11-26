"""API REST análisis IA informes."""

from unittest.mock import patch

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.ia.models.informe_insight import IaInformeInsight
from ewoa.users.tests.factories import AdminFactory, UserFactory


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
def test_post_analisis_201(api_client):
    user = AdminFactory()
    api_client.force_authenticate(user=user)
    payload = {
        "informe_codigo": "demo",
        "informe_titulo": "Demo",
        "datos": {"filas": [[1]], "totales": {"t": 1}},
    }
    insight_payload = {
        "insight": {
            "id": 1,
            "informe_codigo": "demo",
            "informe_titulo": "Demo",
            "filtros_resumen": "",
            "retroalimentacion": "Ok",
            "acciones": ["A"],
            "resumen_corto": "R",
            "created_at": "2026-10-01T00:00:00+00:00",
        },
        "cupo": {
            "limite_mensual": 10,
            "consumo_periodo": 1,
            "disponibles": 9,
            "bloqueado": False,
            "mensaje": "",
            "consumo_periodo_inicio": "2026-10-01",
            "proxima_renovacion": "2026-11-01",
            "fuente_limite": "test",
        },
    }
    with patch(
        "ewoa.ia.views.informe_insight.IaInformeInsightService.generar_analisis",
        return_value=insight_payload,
    ):
        url = reverse("api:ia:ia-informes-analisis")
        response = api_client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["data"]["insight"]["retroalimentacion"] == "Ok"


@pytest.mark.django_db
def test_post_analisis_ia_016_sin_datos(api_client):
    user = AdminFactory()
    api_client.force_authenticate(user=user)
    with patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService"
        ".assert_puede_usar_agente",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService"
        ".assert_cupo_disponible",
    ):
        url = reverse("api:ia:ia-informes-analisis")
        response = api_client.post(
            url,
            {
                "informe_codigo": "x",
                "informe_titulo": "Y",
                "datos": {"filas": []},
            },
            format="json",
        )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "IA_016"


@pytest.mark.django_db
def test_get_cupo(api_client):
    user = AdminFactory()
    api_client.force_authenticate(user=user)
    estado = type(
        "E",
        (),
        {
            "habilitado": True,
            "limite_mensual": 10,
            "consumo_periodo": 2,
            "disponibles": 8,
            "bloqueado": False,
            "mensaje": "",
            "consumo_periodo_inicio": "2026-10-01",
            "proxima_renovacion": "2026-11-01",
            "fuente_limite": "admin_api",
        },
    )()
    with patch(
        "ewoa.ia.views.informe_cupo.InformeIaQuotaService.obtener_estado",
        return_value=estado,
    ):
        url = reverse("api:ia:ia-informes-cupo")
        response = api_client.get(url)

    assert response.status_code == 200
    assert response.data["data"]["disponibles"] == 8
    assert response.data["data"]["habilitado"] is True


@pytest.mark.django_db
def test_get_historial_no_consume_cupo(api_client):
    user = AdminFactory()
    IaInformeInsight.objects.create(
        usuario=user,
        informe_codigo="a",
        informe_titulo="A",
        retroalimentacion="h",
        acciones=[],
    )
    api_client.force_authenticate(user=user)
    with patch(
        "ewoa.ia.views.informe_insight.IaAccessService.assert_puede_usar_agente",
    ):
        url = reverse("api:ia:ia-informes-insights")
        response = api_client.get(url)

    assert response.status_code == 200
    assert len(response.data["data"]["insights"]) == 1


@pytest.mark.django_db
def test_get_historial_filtra_por_informe_codigo(api_client):
    user = AdminFactory()
    IaInformeInsight.objects.create(
        usuario=user,
        informe_codigo="pos_cuadre_caja",
        informe_titulo="Cuadre",
        retroalimentacion="h",
        acciones=[],
    )
    IaInformeInsight.objects.create(
        usuario=user,
        informe_codigo="productos_mas_vendidos",
        informe_titulo="Productos",
        retroalimentacion="p",
        acciones=[],
    )
    api_client.force_authenticate(user=user)
    with patch(
        "ewoa.ia.views.informe_insight.IaAccessService.assert_puede_usar_agente",
    ):
        url = reverse("api:ia:ia-informes-insights")
        response = api_client.get(url, {"informe_codigo": "productos_mas_vendidos"})

    assert response.status_code == 200
    insights = response.data["data"]["insights"]
    assert len(insights) == 1
    assert insights[0]["informe_codigo"] == "productos_mas_vendidos"


@pytest.mark.django_db
def test_post_sin_permiso_403(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    url = reverse("api:ia:ia-informes-analisis")
    response = api_client.post(
        url,
        {
            "informe_codigo": "x",
            "informe_titulo": "Y",
            "datos": {"filas": [[1]]},
        },
        format="json",
    )
    assert response.status_code == 403
