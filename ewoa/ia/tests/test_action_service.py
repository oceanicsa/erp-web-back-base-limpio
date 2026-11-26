from io import BytesIO
from types import SimpleNamespace

import pytest
from django.http import FileResponse
from rest_framework.response import Response

from ewoa.ia.errors import IaAccionNoEjecutableError, IaAccionNoRegistradaError
from ewoa.ia.services.action_service import IaActionService
from ewoa.ia.services.dashboard_context_service import IaDashboardContextService


def test_action_service_returns_missing_params_without_executing(monkeypatch):
    monkeypatch.setattr(
        IaActionService,
        "_load_catalog",
        staticmethod(
            lambda: {
                "informe_demo": {
                    "description": "Demo",
                    "endpoint": "/api/demo/",
                    "method": "GET",
                    "required_params": ["fecha_desde", "fecha_hasta"],
                    "optional_params": ["bodega_id"],
                    "defaults": {},
                    "execute_when_complete": True,
                }
            }
        ),
    )

    resolution = IaActionService.resolve(
        user=None,
        action_name="informe_demo",
        params={"fecha_desde": "2026-05-01"},
    )

    assert resolution.executed is False
    assert resolution.missing_params == ["fecha_hasta"]
    assert resolution.provided_params["fecha_desde"] == "2026-05-01"


def test_action_service_executes_when_params_complete(monkeypatch):
    monkeypatch.setattr(
        IaActionService,
        "_load_catalog",
        staticmethod(
            lambda: {
                "informe_demo": {
                    "description": "Demo",
                    "endpoint": "/api/demo/",
                    "method": "GET",
                    "required_params": ["fecha_desde", "fecha_hasta"],
                    "optional_params": [],
                    "defaults": {"imprimir": False},
                    "execute_when_complete": True,
                }
            }
        ),
    )
    monkeypatch.setattr(
        IaActionService,
        "_execute_internal_action",
        classmethod(
            lambda cls, *, user, endpoint, method, params: {
                "message": "ok",
                "data": {
                    "endpoint": endpoint,
                    "method": method,
                    "params": params,
                },
            }
        ),
    )

    resolution = IaActionService.resolve(
        user=None,
        action_name="informe_demo",
        params={"fecha_desde": "2026-05-01", "fecha_hasta": "2026-05-31"},
    )

    assert resolution.executed is True
    assert resolution.missing_params == []
    assert resolution.result_message == "ok"
    assert resolution.result["data"]["params"]["imprimir"] is False


def test_action_service_raises_if_action_is_not_registered(monkeypatch):
    monkeypatch.setattr(IaActionService, "_load_catalog", staticmethod(lambda: {}))

    with pytest.raises(IaAccionNoRegistradaError):
        IaActionService.resolve(user=None, action_name="desconocida", params={})


def test_action_service_raises_if_endpoint_is_missing(monkeypatch):
    monkeypatch.setattr(
        IaActionService,
        "_load_catalog",
        staticmethod(
            lambda: {
                "informe_demo": {
                    "description": "Demo",
                    "endpoint": "",
                    "method": "GET",
                    "required_params": [],
                    "optional_params": [],
                    "defaults": {},
                    "execute_when_complete": True,
                }
            }
        ),
    )

    with pytest.raises(IaAccionNoEjecutableError):
        IaActionService.resolve(user=None, action_name="informe_demo", params={})


def test_action_service_executes_dashboard_handler(monkeypatch):
    monkeypatch.setattr(
        IaActionService,
        "_load_catalog",
        staticmethod(
            lambda: {
                "dashboard_summary": {
                    "description": "Resumen dashboard",
                    "handler": "dashboard_summary",
                    "method": "LOCAL",
                    "required_params": [],
                    "optional_params": ["indicadores", "modulo_activo"],
                    "defaults": {},
                    "continue_with_microservice": True,
                    "category": "dashboard",
                    "execute_when_complete": True,
                }
            }
        ),
    )
    monkeypatch.setattr(
        IaDashboardContextService,
        "build_snapshot",
        classmethod(lambda cls, *, indicadores=None: {"ventas_kpi": {"hoy": 10}}),
    )
    monkeypatch.setattr(
        IaDashboardContextService,
        "normalize_indicators",
        classmethod(lambda cls, indicadores=None: ["ventas_kpi"]),
    )
    monkeypatch.setattr(
        IaDashboardContextService,
        "available_indicators",
        classmethod(lambda cls: ["ventas_kpi"]),
    )

    resolution = IaActionService.resolve(
        user=None,
        action_name="dashboard_summary",
        params={"indicadores": ["ventas_kpi"], "modulo_activo": "inventario"},
    )

    assert resolution.executed is True
    assert resolution.handler == "dashboard_summary"
    assert resolution.category == "dashboard"
    assert resolution.continue_with_microservice is True
    assert resolution.result["dashboard_snapshot"]["ventas_kpi"]["hoy"] == 10


def test_serialize_response_file_response_returns_metadata():
    response = FileResponse(BytesIO(b"pdf"), content_type="application/pdf")
    response.headers["Content-Disposition"] = 'attachment; filename="reporte.pdf"'

    # pylint: disable=protected-access
    data = IaActionService._serialize_response(
        response, user=SimpleNamespace(id=1)
    )

    assert data["message"] == "Reporte generado y entregado."
    assert data["report_status"] == "generated_and_delivered"
    assert data["file_response"] is True
    assert data["filename"] == "reporte.pdf"
    assert data["content_type"] == "application/pdf"
    assert data.get("url_descarga")


def test_serialize_response_error_response_raises():
    response = Response({"detail": "fallo interno"}, status=400)

    with pytest.raises(IaAccionNoEjecutableError):
        # pylint: disable=protected-access
        IaActionService._serialize_response(response, user=SimpleNamespace(id=1))
