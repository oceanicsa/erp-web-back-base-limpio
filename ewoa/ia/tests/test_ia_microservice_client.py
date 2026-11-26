import pytest

from ewoa.ia.errors.errores_ia import IaContratoMicroservicioError
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "https://consultasiaerp.oceanicsa.com",
            "https://consultasiaerp.oceanicsa.com",
        ),
        (
            "https://consultasiaerp.oceanicsa.com/v1/interpret",
            "https://consultasiaerp.oceanicsa.com",
        ),
        (
            "https://consultasiaerp.oceanicsa.com/v1/interpret/",
            "https://consultasiaerp.oceanicsa.com",
        ),
    ],
)
def test_normalize_base_url_strips_v1_interpret_suffix(raw, expected):
    # pylint: disable=protected-access
    assert IaMicroserviceClient._normalize_base_url(raw) == expected


def test_normalize_text_response_ok():
    # pylint: disable=protected-access
    data = IaMicroserviceClient._normalize_response(
        {"type": "text", "message": "respuesta final"}
    )
    assert data["type"] == "text"
    assert data["message"] == "respuesta final"


def test_normalize_query_response_ok():
    # pylint: disable=protected-access
    data = IaMicroserviceClient._normalize_response(
        {"type": "query", "sql": "SELECT 1", "requires_confirmation": False}
    )
    assert data["type"] == "query"
    assert data["sql"] == "SELECT 1"
    assert data["requires_confirmation"] is False


def test_normalize_query_sets_requires_confirmation_by_default():
    # pylint: disable=protected-access
    data = IaMicroserviceClient._normalize_response(
        {"type": "query", "sql": "SELECT 1"}
    )
    assert data["type"] == "query"
    assert data["requires_confirmation"] is True


def test_normalize_action_response_ok():
    # pylint: disable=protected-access
    data = IaMicroserviceClient._normalize_response(
        {
            "type": "action",
            "action_name": "informe_ventas_pos",
            "params": {"fecha_desde": "2026-05-01"},
        }
    )
    assert data["type"] == "action"
    assert data["action_name"] == "informe_ventas_pos"
    assert data["params"]["fecha_desde"] == "2026-05-01"


def test_normalize_legacy_sql_action_as_query():
    # pylint: disable=protected-access
    data = IaMicroserviceClient._normalize_response(
        {"action": "sql", "sql": "SELECT 1"}
    )
    assert data["type"] == "query"
    assert data["sql"] == "SELECT 1"


def test_normalize_invalid_type_raises():
    # pylint: disable=protected-access
    with pytest.raises(IaContratoMicroservicioError):
        IaMicroserviceClient._normalize_response({"type": "otro"})


def test_normalize_text_without_message_raises():
    # pylint: disable=protected-access
    with pytest.raises(IaContratoMicroservicioError):
        IaMicroserviceClient._normalize_response({"type": "text"})


def test_normalize_action_without_dict_params_raises():
    # pylint: disable=protected-access
    with pytest.raises(IaContratoMicroservicioError):
        IaMicroserviceClient._normalize_response(
            {
                "type": "action",
                "action_name": "inventario_resumen_ventas_pdf",
                "params": ["fecha_desde"],
            }
        )


def test_agent_round_fields():
    # pylint: disable=protected-access
    fields = IaMicroserviceClient._agent_round_fields(1)
    assert fields == {"depth": 1, "max_depth": 2, "round": 2}


def test_continue_after_query_payload_includes_depth(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["json"] = json

        class Resp:
            status_code = 200

            @staticmethod
            def raise_for_status():
                return None

            @staticmethod
            def json():
                return {"type": "text", "message": "ok"}

        return Resp()

    monkeypatch.setattr(
        "ewoa.ia.services.ia_microservice_client.requests.post", fake_post
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "_base_url",
        staticmethod(lambda: "https://ia.test"),
    )

    IaMicroserviceClient.continue_after_query(
        pregunta="test",
        session_id=1,
        empresa_id=2,
        contexto_negocio="ctx",
        modulo_activo="pos",
        historial=[],
        resultados={"sql": "SELECT 1", "columnas": [], "filas": [], "total_filas": 0},
        depth=1,
    )

    assert captured["json"]["depth"] == 1
    assert captured["json"]["max_depth"] == 2
    assert captured["json"]["round"] == 2
    assert captured["json"]["type"] == "query_result"
