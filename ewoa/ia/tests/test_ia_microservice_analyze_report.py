import pytest
import requests

from ewoa.ia.errors.errores_ia import (
    IaContratoMicroservicioError,
    IaMicroservicioError,
)
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient


def test_normalize_base_url_strips_informe_analisis_suffix():
    raw = "https://consultasiaerp.oceanicsa.com/informe/analisis"
    assert (
        IaMicroserviceClient._normalize_base_url(raw)
        == "https://consultasiaerp.oceanicsa.com"
    )


def test_normalize_analyze_report_aliases():
    data = IaMicroserviceClient._normalize_analyze_report_response(
        {
            "feedback": "Desde feedback",
            "actions": ["Una"],
            "resumen": "Corto",
        }
    )
    assert "feedback" in data["retroalimentacion"].lower()
    assert data["acciones"] == ["Una"]
    assert data["resumen_corto"] == "Corto"


def test_normalize_analyze_report_acciones_string_multilinea():
    data = IaMicroserviceClient._normalize_analyze_report_response(
        {
            "retroalimentacion": "Hechos",
            "acciones": "Primera\n\nSegunda",
        }
    )
    assert len(data["acciones"]) == 2


def test_analyze_report_sin_url_lanza_error(monkeypatch):
    monkeypatch.setattr(
        IaMicroserviceClient, "_base_url", staticmethod(lambda: "")
    )
    with pytest.raises(IaMicroservicioError):
        IaMicroserviceClient.analyze_report(
            informe_codigo="c",
            informe_titulo="T",
            contexto_negocio="ctx",
            empresa_id=1,
            usuario_id=2,
            modulo_activo="reportes",
            filtros={},
            datos={"filas": [[1]], "total_filas": 1},
            filtros_resumen="filtros",
        )


def test_analyze_report_post_payload(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["json"] = json

        class Resp:
            @staticmethod
            def raise_for_status():
                return None

            @staticmethod
            def json():
                return {
                    "retroalimentacion": "ok",
                    "acciones": ["a"],
                    "resumen_corto": "r",
                }

        return Resp()

    monkeypatch.setattr(
        "ewoa.ia.services.ia_microservice_client.requests.post", fake_post
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "_base_url",
        staticmethod(lambda: "https://ia.test"),
    )
    IaMicroserviceClient.analyze_report(
        informe_codigo="cod",
        informe_titulo="tit",
        contexto_negocio="neg",
        empresa_id=5,
        usuario_id=6,
        modulo_activo="reportes",
        filtros={"a": 1},
        datos={"filas": []},
        filtros_resumen="res",
    )
    assert captured["url"] == "https://ia.test/informe/analisis"
    assert captured["json"]["filtros_resumen"] == "res"
    assert captured["json"]["informe_codigo"] == "cod"


def test_analyze_report_incluye_directrices_analisis(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["json"] = json

        class Resp:
            @staticmethod
            def raise_for_status():
                return None

            @staticmethod
            def json():
                return {
                    "retroalimentacion": "ok",
                    "acciones": ["Meta ventas"],
                    "resumen_corto": "r",
                }

        return Resp()

    monkeypatch.setattr(
        "ewoa.ia.services.ia_microservice_client.requests.post", fake_post
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "_base_url",
        staticmethod(lambda: "https://ia.test"),
    )
    IaMicroserviceClient.analyze_report(
        informe_codigo="cod",
        informe_titulo="tit",
        contexto_negocio="neg",
        empresa_id=5,
        usuario_id=6,
        modulo_activo="reportes",
        filtros={},
        datos={"filas": []},
        directrices_analisis="=== INSTRUCCIONES ===",
    )
    assert captured["json"]["directrices_analisis"] == "=== INSTRUCCIONES ==="


def test_analyze_report_request_error(monkeypatch):
    def fail_post(*args, **kwargs):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(
        "ewoa.ia.services.ia_microservice_client.requests.post", fail_post
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "_base_url",
        staticmethod(lambda: "https://ia.test"),
    )
    with pytest.raises(IaMicroservicioError):
        IaMicroserviceClient.analyze_report(
            informe_codigo="c",
            informe_titulo="T",
            contexto_negocio="",
            empresa_id=None,
            usuario_id=1,
            modulo_activo="reportes",
            filtros={},
            datos={"filas": [[1]]},
        )


def test_normalize_analyze_report_ok():
    data = IaMicroserviceClient._normalize_analyze_report_response(
        {
            "retroalimentacion": "Los datos muestran alza.",
            "acciones": ["Revisar margen", "Contactar clientes"],
            "resumen_corto": "Alza en ventas",
        }
    )
    assert "alza" in data["retroalimentacion"].lower()
    assert len(data["acciones"]) == 2
    assert data["resumen_corto"] == "Alza en ventas"


def test_normalize_analyze_report_sin_campos_raises():
    with pytest.raises(IaContratoMicroservicioError):
        IaMicroserviceClient._normalize_analyze_report_response({})
