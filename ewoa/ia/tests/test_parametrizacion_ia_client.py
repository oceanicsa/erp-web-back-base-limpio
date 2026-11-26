"""Cliente IA parametrización vía /informe/analisis."""

from unittest.mock import patch

from ewoa.ia.services.parametrizacion_ia_client import (
    INFORME_CODIGO,
    ParametrizacionIaClient,
)


def test_interpretar_llama_informe_analisis_con_codigo_agente():
    capturado = {}

    def fake_request(payload):
        capturado["payload"] = payload
        return {
            "retroalimentacion": "Gracias, sigamos con IVA.",
            "acciones": [],
            "resumen_corto": "IVA",
        }

    payload = {
        "mensaje": "sí",
        "historial": [{"rol": "usuario", "contenido": "hola"}],
        "session_id": 3,
        "empresa_id": 13,
        "usuario_id": 5,
        "estado": {"datos_generales": {"faltante": False}},
        "catalogo_acciones": [],
        "tarifas_inc": [],
    }
    with patch.object(
        ParametrizacionIaClient,
        "_armar_datos",
        return_value={"texto_resumen": "x", "contexto_parametrizacion": {}},
    ), patch(
        "ewoa.ia.services.parametrizacion_ia_client.IaAccessService.get_contexto_negocio",
        return_value="ctx",
    ), patch(
        "ewoa.ia.services.parametrizacion_ia_client.IaMicroserviceClient"
        ".request_informe_analisis",
        side_effect=fake_request,
    ):
        out = ParametrizacionIaClient.interpretar(payload)

    assert capturado["payload"]["informe_codigo"] == INFORME_CODIGO
    assert capturado["payload"]["usuario_id"] == 5
    assert out["message"] == "Gracias, sigamos con IVA."
    assert out["proposed_actions"] == []


def test_mapear_json_en_retroalimentacion():
    crudo = {
        "retroalimentacion": (
            '{"message":"¿Confirmas IVA?",'
            '"proposed_actions":[{"action":"actualizar_responsable_iva",'
            '"params":{"responsable_iva":true}}],'
            '"extractions":[],"confirma_pendiente":false}'
        )
    }
    out = ParametrizacionIaClient._mapear_respuesta(crudo)
    assert "IVA" in out["message"]
    assert len(out["proposed_actions"]) == 1
