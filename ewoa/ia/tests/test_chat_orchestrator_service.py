from types import SimpleNamespace

import pytest

from ewoa.ia.errors import IaConfirmacionSqlInvalidaError
from ewoa.ia.models.auditoria import IaActionType
from ewoa.ia.services.action_service import IaActionResolution, IaActionService
from ewoa.ia.services.chat_orchestrator_service import IaChatOrchestratorService
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient
from ewoa.ia.services.readonly_query_service import IaReadonlyQueryService
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService


def test_flujo_query_returns_confirmation_metadata_without_executing(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.chat_orchestrator_service.settings.IA_SQL_REQUIRES_USER_CONFIRMATION",
        True,
    )
    captured = {}

    def fake_validate(sql):
        captured["validated_sql"] = sql

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata):
        del conversacion
        return {"contenido": contenido, "metadata": metadata}

    def fake_execute(_cls, **kwargs):
        del kwargs
        raise AssertionError("No debe ejecutar SQL si requiere confirmacion")

    monkeypatch.setattr(IaSqlSafetyService, "validate", staticmethod(fake_validate))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_ejecutar_query_confirmada",
        classmethod(fake_execute),
    )

    # pylint: disable=protected-access
    result = IaChatOrchestratorService._flujo_query(
        user=None,
        conversacion=SimpleNamespace(modulo_activo="inventario"),
        pregunta="Muestrame las ventas de hoy",
        respuesta={
            "type": "query",
            "sql": "SELECT 1",
            "requires_confirmation": True,
            "message": "Confirma la consulta",
        },
        contexto_negocio="Empresa demo",
        historial=[],
        depth=0,
    )

    assert captured["validated_sql"] == "SELECT 1"
    assert result["contenido"] == "Confirma la consulta"
    assert result["metadata"]["type"] == "query"
    assert result["metadata"]["sql_propuesto"] == "SELECT 1"
    assert result["metadata"]["requires_confirmation"] is True


def test_extraer_query_embebida_en_message_duplicada():
    bloque = (
        '{"type":"query","sql":"SELECT 1","requires_confirmation":false,'
        '"message":"Voy a consultar."}'
    )
    message = f"{bloque}\n\n{bloque}"

    data = IaChatOrchestratorService._extraer_query_embebida_en_message(message)

    assert data is not None
    assert data["sql"] == "SELECT 1"


def test_message_es_json_query_embebido_false_para_texto_normal():
    assert not IaChatOrchestratorService._message_es_json_query_embebido(
        "Los terceros con más ventas son Acme y Beta."
    )


def test_resolver_text_con_action_embebida_ejecuta_flujo_action(monkeypatch):
    captured = {}

    def fake_flujo_action(_cls, **kwargs):
        captured["respuesta"] = kwargs["respuesta"]
        return {"contenido": "ok", "metadata": {"type": "action"}}

    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_flujo_action",
        classmethod(fake_flujo_action),
    )

    action_json = (
        '{"type":"action","action_name":"dashboard_summary",'
        '"params":{"indicadores":["ventas_kpi"]},'
        '"message":"Consultando el resumen de ventas del dashboard."}'
    )
    IaChatOrchestratorService._resolver_respuesta_microservicio(
        user=None,
        conversacion=SimpleNamespace(modulo_activo="general"),
        pregunta="resumen de ventas",
        respuesta={"type": "text", "message": f"{action_json}\n\n{action_json}"},
        contexto_negocio="",
        historial=[],
        depth=0,
    )

    assert captured["respuesta"]["action_name"] == "dashboard_summary"


def test_mensaje_humano_de_respuesta_embebida_action():
    raw = (
        '{"type":"action","action_name":"dashboard_summary",'
        '"params":{"indicadores":["ventas_kpi"]},'
        '"message":"Consultando el resumen de ventas del dashboard."}'
    )
    assert (
        IaChatOrchestratorService._mensaje_humano_de_respuesta_embebida(raw)
        == "Consultando el resumen de ventas del dashboard."
    )


def test_sanitizar_mensaje_quita_json_intent_clarify_embebido():
    raw = (
        "No encontré un cliente activo con la identificación 222222222222. "
        '{"type":"text","message":"No encontré un cliente activo.",'
        '"intent":"clarify"}'
    )
    limpio = IaChatOrchestratorService._sanitizar_mensaje_usuario(raw)
    assert "intent" not in limpio.lower()
    assert "clarify" not in limpio
    assert "No encontré un cliente activo." in limpio


def test_sanitizar_mensaje_quita_cola_parcial_intent():
    raw = (
        "El producto 1005 y la bodega Principal sí están disponibles. "
        'intent":"clarify"}'
    )
    limpio = IaChatOrchestratorService._sanitizar_mensaje_usuario(raw)
    assert limpio == "El producto 1005 y la bodega Principal sí están disponibles."


def test_enriquecer_resultados_agrega_tercero_por_identificacion(monkeypatch):
    tercero = SimpleNamespace(
        id=99,
        identificacion="222222222222",
        descripcion="Consumidor Final",
        nombre_completo="Consumidor Final",
    )

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service._buscar_terceros_por_texto",
        lambda texto: [tercero] if texto == "222222222222" else [],
    )

    resultados = {
        "columnas": ["catalogo", "id", "referencia", "nombre"],
        "filas": [
            ["producto", 6, "1005", "ProductoCuatro"],
            ["bodega", 1, "01", "Principal"],
        ],
        "total_filas": 2,
    }
    out = IaChatOrchestratorService._enriquecer_resultados_resolucion_local(
        "factura cliente 222222222222 bodega principal",
        resultados,
    )
    assert out["total_filas"] == 3
    assert any(row[0] == "tercero" and row[2] == "222222222222" for row in out["filas"])


def test_colapsar_tipo_identificacion_tercero_por_numero():
    resultados = {
        "columnas": ["id", "descripcion", "codigo_dian"],
        "filas": [
            [3, "Cédula de ciudadanía", "13"],
            [5, "Cédula de extranjería", "22"],
        ],
        "total_filas": 2,
    }
    historial = [
        {"contenido": "créame el tercero jose uhia"},
        {"contenido": "12345123"},
    ]
    out = IaChatOrchestratorService._colapsar_resultados_tipo_identificacion_tercero(
        pregunta="cédula y natural",
        historial=historial,
        sql="SELECT id, descripcion, codigo_dian FROM ttp_dian_tipo_identificacion",
        resultados=resultados,
    )
    assert out["total_filas"] == 1
    assert out["filas"][0][2] == "13"


def test_resolver_text_con_query_embebida_ejecuta_flujo_query(monkeypatch):
    captured = {}

    def fake_flujo_query(_cls, **kwargs):
        captured["respuesta"] = kwargs["respuesta"]
        return {"contenido": "ok", "metadata": {"type": "query"}}

    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_flujo_query",
        classmethod(fake_flujo_query),
    )

    query_json = (
        '{"type":"query","sql":"SELECT 1","requires_confirmation":false,'
        '"message":"Voy a consultar."}'
    )
    IaChatOrchestratorService._resolver_respuesta_microservicio(
        user=None,
        conversacion=SimpleNamespace(modulo_activo="inventario"),
        pregunta="top terceros",
        respuesta={"type": "text", "message": query_json},
        contexto_negocio="",
        historial=[],
        depth=0,
    )

    assert captured["respuesta"]["type"] == "query"
    assert captured["respuesta"]["sql"] == "SELECT 1"


def test_build_missing_params_user_message_uses_friendly_labels():
    resolution = IaActionResolution(
        action_name="inventario_resumen_ventas_pdf",
        description="Resumen de ventas de inventario en PDF",
        required_params=["fecha_desde", "fecha_hasta", "tipos_documento"],
        optional_params=[],
        provided_params={},
        missing_params=["fecha_desde", "tipos_documento"],
        execute_when_complete=True,
        executed=False,
        result=None,
        result_message="",
    )

    mensaje = IaChatOrchestratorService._build_missing_params_user_message(resolution)

    assert "inventario_resumen_ventas_pdf" not in mensaje
    assert "fecha_desde" not in mensaje
    assert "tipos_documento" not in mensaje
    assert "fecha inicial del periodo" in mensaje
    assert "tipos de documento" in mensaje
    assert "Resumen de ventas" in mensaje


def test_build_missing_params_user_message_prefers_microservice_text():
    resolution = IaActionResolution(
        action_name="inventario_resumen_ventas_pdf",
        description="Resumen de ventas",
        required_params=["fecha_desde"],
        optional_params=[],
        provided_params={},
        missing_params=["fecha_desde"],
        execute_when_complete=True,
        executed=False,
        result=None,
        result_message="",
    )

    mensaje = IaChatOrchestratorService._build_missing_params_user_message(
        resolution,
        microservice_message="¿Desde qué fecha quieres el reporte?",
    )

    assert mensaje == "¿Desde qué fecha quieres el reporte?"


def test_flujo_query_auto_executes_when_user_confirmation_disabled(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.chat_orchestrator_service.settings.IA_SQL_REQUIRES_USER_CONFIRMATION",
        False,
    )
    captured = {}

    def fake_execute(_cls, **kwargs):
        captured["execute"] = kwargs
        return {"contenido": "Listo", "metadata": {"type": "text"}}

    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_ejecutar_query_confirmada",
        classmethod(fake_execute),
    )

    # pylint: disable=protected-access
    result = IaChatOrchestratorService._flujo_query(
        user=None,
        conversacion=SimpleNamespace(id=1, modulo_activo="inventario"),
        pregunta="Ventas de hoy",
        respuesta={
            "type": "query",
            "sql": "SELECT 1",
            "requires_confirmation": True,
            "message": "Confirma la consulta",
        },
        contexto_negocio="Empresa demo",
        historial=[],
        depth=0,
    )

    assert captured["execute"]["sql"] == "SELECT 1"
    assert result["contenido"] == "Listo"


def test_assert_sql_confirmation_matches_last_proposal_ok():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **kwargs: SimpleNamespace(
                order_by=lambda *args: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={
                            "type": "query",
                            "sql_propuesto": "SELECT 1",
                            "requires_confirmation": True,
                        }
                    )
                )
            )
        )
    )

    # pylint: disable=protected-access
    IaChatOrchestratorService._assert_sql_confirmation_matches_last_proposal(
        conversacion=conversacion,
        sql="SELECT 1",
    )


def test_assert_sql_confirmation_matches_last_proposal_raises_for_different_sql():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **kwargs: SimpleNamespace(
                order_by=lambda *args: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={
                            "type": "query",
                            "sql_propuesto": "SELECT 1",
                            "requires_confirmation": True,
                        }
                    )
                )
            )
        )
    )

    with pytest.raises(IaConfirmacionSqlInvalidaError):
        # pylint: disable=protected-access
        IaChatOrchestratorService._assert_sql_confirmation_matches_last_proposal(
            conversacion=conversacion,
            sql="SELECT 2",
        )


def test_ejecutar_query_confirmada_envia_resultados_y_guarda_resumen(monkeypatch):
    captured = {}
    resultados = {
        "sql": "SELECT 1",
        "columnas": ["total"],
        "filas": [[99]],
        "total_filas": 1,
    }

    def fake_execute(user, sql):
        captured["execute"] = {"user": user, "sql": sql}
        return resultados

    def fake_continue_after_query(
        _cls,
        *,
        pregunta,
        session_id,
        empresa_id,
        contexto_negocio,
        modulo_activo,
        historial,
        resultados,
        depth=1,
    ):
        captured["continue_after_query"] = {
            "pregunta": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            "resultados": resultados,
            "depth": depth,
        }
        return {"type": "text", "message": "Resumen final"}

    def fake_registrar(_cls, **kwargs):
        captured["audit"] = kwargs

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata):
        captured["saved"] = {
            "conversacion": conversacion,
            "contenido": contenido,
            "metadata": metadata,
        }
        return {"contenido": contenido, "metadata": metadata}

    monkeypatch.setattr(IaReadonlyQueryService, "execute", staticmethod(fake_execute))
    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_query",
        classmethod(fake_continue_after_query),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        classmethod(fake_registrar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )

    conversacion = SimpleNamespace(id=7, modulo_activo="inventario")
    # pylint: disable=protected-access
    result = IaChatOrchestratorService._ejecutar_query_confirmada(
        user="user-demo",
        conversacion=conversacion,
        pregunta="Cuanto vendi hoy",
        sql="SELECT 1",
        contexto_negocio="Empresa demo",
        historial=[{"rol": "user", "contenido": "hola"}],
    )

    assert captured["execute"]["sql"] == "SELECT 1"
    assert captured["continue_after_query"]["modulo_activo"] == "inventario"
    assert captured["continue_after_query"]["session_id"] == 7
    assert captured["continue_after_query"]["empresa_id"] is None
    assert captured["continue_after_query"]["resultados"]["total_filas"] == 1
    assert captured["continue_after_query"]["depth"] == 1
    assert captured["audit"]["action_type"] == IaActionType.SQL
    assert captured["audit"]["filas_devueltas"] == 1
    assert captured["saved"]["contenido"] == "Resumen final"
    assert captured["saved"]["metadata"]["query_result"]["sql_ejecutado"] == "SELECT 1"
    assert result["contenido"] == "Resumen final"


def test_flujo_action_returns_missing_required_params(monkeypatch):
    captured = {}
    resolution = IaActionResolution(
        action_name="inventario_resumen_ventas_pdf",
        description="Resumen ventas",
        endpoint="/api/inventario/resumen-ventas/pdf/",
        method="GET",
        required_params=["fecha_desde", "fecha_hasta"],
        optional_params=["agrupado_por"],
        provided_params={"fecha_desde": "2026-05-01"},
        missing_params=["fecha_hasta"],
        execute_when_complete=True,
        executed=False,
        result=None,
        result_message="",
    )

    def fake_resolve(_cls, *, user, action_name, params, erp_confirmed=False):
        captured["resolve"] = {
            "user": user,
            "action_name": action_name,
            "params": params,
        }
        return resolution

    def fake_registrar(_cls, **kwargs):
        captured["audit"] = kwargs

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata):
        del conversacion
        captured["saved"] = {"contenido": contenido, "metadata": metadata}
        return {"contenido": contenido, "metadata": metadata}

    monkeypatch.setattr(IaActionService, "resolve", classmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        classmethod(fake_registrar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )

    # pylint: disable=protected-access
    result = IaChatOrchestratorService._flujo_action(
        user="user-demo",
        conversacion=SimpleNamespace(modulo_activo="inventario"),
        pregunta="Genera el resumen de ventas",
        respuesta={
            "type": "action",
            "action_name": "inventario_resumen_ventas_pdf",
            "params": {"fecha_desde": "2026-05-01"},
        },
        contexto_negocio="Empresa demo",
        historial=[],
        depth=0,
    )

    assert captured["resolve"]["action_name"] == "inventario_resumen_ventas_pdf"
    assert captured["audit"]["action_type"] == IaActionType.REPORT
    assert captured["saved"]["metadata"] == {
        "type": "action",
        "action_name": "inventario_resumen_ventas_pdf",
        "category": "report",
        "missing_params": ["fecha_hasta"],
    }
    assert "fecha final del periodo" in result["contenido"]


def test_flujo_action_dashboard_continues_with_microservice(monkeypatch):
    captured = {}
    resolution = IaActionResolution(
        action_name="dashboard_summary",
        description="Resumen dashboard",
        endpoint="",
        method="LOCAL",
        handler="dashboard_summary",
        category="dashboard",
        continue_with_microservice=True,
        required_params=[],
        optional_params=["indicadores"],
        provided_params={"indicadores": ["ventas_kpi"]},
        missing_params=[],
        execute_when_complete=True,
        executed=True,
        result={"dashboard_snapshot": {"ventas_kpi": {"hoy": 12}}},
        result_message="Contexto dashboard obtenido correctamente.",
    )

    def fake_resolve(_cls, *, user, action_name, params, erp_confirmed=False):
        captured["resolve"] = {
            "user": user,
            "action_name": action_name,
            "params": params,
        }
        return resolution

    def fake_continue_after_action(
        _cls,
        *,
        pregunta,
        session_id,
        empresa_id,
        contexto_negocio,
        modulo_activo,
        historial,
        action_name,
        params,
        result,
        depth=1,
    ):
        captured["continue_after_action"] = {
            "pregunta": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            "action_name": action_name,
            "params": params,
            "result": result,
            "depth": depth,
        }
        return {"type": "text", "message": "Ventas hoy 12"}

    def fake_registrar(_cls, **kwargs):
        captured["audit"] = kwargs

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata):
        del conversacion
        captured["saved"] = {"contenido": contenido, "metadata": metadata}
        return {"contenido": contenido, "metadata": metadata}

    monkeypatch.setattr(IaActionService, "resolve", classmethod(fake_resolve))
    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_action",
        classmethod(fake_continue_after_action),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        classmethod(fake_registrar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )

    # pylint: disable=protected-access
    result = IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(empresa_id=55),
        conversacion=SimpleNamespace(id=7, modulo_activo="inventario"),
        pregunta="Como van las ventas?",
        respuesta={
            "type": "action",
            "action_name": "dashboard_summary",
            "params": {"indicadores": ["ventas_kpi"]},
        },
        contexto_negocio="Empresa demo",
        historial=[{"rol": "user", "contenido": "hola"}],
        depth=0,
    )

    assert captured["resolve"]["action_name"] == "dashboard_summary"
    assert captured["continue_after_action"]["session_id"] == 7
    assert captured["continue_after_action"]["empresa_id"] == 55
    assert captured["continue_after_action"]["action_name"] == "dashboard_summary"
    assert captured["continue_after_action"]["depth"] == 1
    assert captured["audit"]["action_type"] == IaActionType.DASHBOARD
    assert captured["saved"]["metadata"] == {
        "type": "action",
        "action_name": "dashboard_summary",
        "category": "dashboard",
    }
    assert result["contenido"] == "Ventas hoy 12"


def test_flujo_action_report_continues_with_microservice(monkeypatch):
    captured = {}
    resolution = IaActionResolution(
        action_name="inventario_resumen_ventas_pdf",
        description="Resumen ventas PDF",
        endpoint="/api/inventario/resumen-ventas/pdf/",
        method="GET",
        category="report",
        continue_with_microservice=True,
        required_params=["fecha_desde", "fecha_hasta", "tipos_documento"],
        optional_params=["agrupado_por"],
        provided_params={
            "fecha_desde": "2026-05-01",
            "fecha_hasta": "2026-05-25",
            "tipos_documento": "1,2,3",
        },
        missing_params=[],
        execute_when_complete=True,
        executed=True,
        result={
            "message": "Reporte generado y entregado.",
            "report_status": "generated_and_delivered",
            "file_response": True,
            "filename": "reporte.pdf",
            "content_type": "application/pdf",
        },
        result_message="Reporte generado y entregado.",
    )

    def fake_resolve(_cls, *, user, action_name, params, erp_confirmed=False):
        captured["resolve"] = {
            "user": user,
            "action_name": action_name,
            "params": params,
        }
        return resolution

    def fake_continue_after_action(
        _cls,
        *,
        pregunta,
        session_id,
        empresa_id,
        contexto_negocio,
        modulo_activo,
        historial,
        action_name,
        params,
        result,
        depth=1,
    ):
        captured["continue_after_action"] = {
            "pregunta": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
            "action_name": action_name,
            "params": params,
            "result": result,
            "depth": depth,
        }
        return {"type": "text", "message": "Reporte enviado al usuario"}

    def fake_registrar(_cls, **kwargs):
        captured["audit"] = kwargs

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata):
        del conversacion
        captured["saved"] = {"contenido": contenido, "metadata": metadata}
        return {"contenido": contenido, "metadata": metadata}

    monkeypatch.setattr(IaActionService, "resolve", classmethod(fake_resolve))
    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_action",
        classmethod(fake_continue_after_action),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        classmethod(fake_registrar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )

    # pylint: disable=protected-access
    result = IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(empresa_id=55),
        conversacion=SimpleNamespace(id=9, modulo_activo="reportes"),
        pregunta="Genera el resumen de ventas",
        respuesta={
            "type": "action",
            "action_name": "inventario_resumen_ventas_pdf",
            "params": {
                "fecha_desde": "2026-05-01",
                "fecha_hasta": "2026-05-25",
                "tipos_documento": "1,2,3",
            },
        },
        contexto_negocio="Empresa demo",
        historial=[{"rol": "user", "contenido": "hola"}],
        depth=0,
    )

    assert captured["resolve"]["action_name"] == "inventario_resumen_ventas_pdf"
    assert captured["continue_after_action"]["session_id"] == 9
    assert captured["continue_after_action"]["empresa_id"] == 55
    assert captured["continue_after_action"]["depth"] == 1
    assert (
        captured["continue_after_action"]["result"]["report_status"]
        == "generated_and_delivered"
    )
    assert captured["audit"]["action_type"] == IaActionType.REPORT
    assert captured["saved"]["metadata"] == {
        "type": "action",
        "action_name": "inventario_resumen_ventas_pdf",
        "category": "report",
        "report_delivery": {
            "mode": "frontend_download",
            "method": "GET",
            "endpoint": "/api/inventario/resumen-ventas/pdf/",
            "params": {
                "fecha_desde": "2026-05-01",
                "fecha_hasta": "2026-05-25",
                "tipos_documento": "1,2,3",
            },
            "filename": "reporte.pdf",
            "content_type": "application/pdf",
            "status": "generated_and_delivered",
        },
    }
    assert result["contenido"] == "Reporte enviado al usuario"
