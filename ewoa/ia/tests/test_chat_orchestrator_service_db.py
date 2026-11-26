import pytest

from ewoa.ia.errors import IaConfirmacionSqlInvalidaError
from ewoa.ia.models import IaConversacion, IaMensaje
from ewoa.ia.models.auditoria import IaActionType, IaConsultaAuditoria
from ewoa.ia.models.conversacion import IaModuloActivo
from ewoa.ia.services import chat_orchestrator_service as orchestrator_module
from ewoa.ia.services.access_service import IaAccessService
from ewoa.ia.services.action_service import IaActionResolution, IaActionService
from ewoa.ia.services.chat_orchestrator_service import IaChatOrchestratorService
from ewoa.ia.services.dashboard_context_service import IaDashboardContextService
from ewoa.ia.services.ia_microservice_client import IaMicroserviceClient
from ewoa.ia.services.quota_service import IaQuotaService, IaQuotaStatus
from ewoa.ia.services.readonly_query_service import IaReadonlyQueryService
from ewoa.ia.services.session_service import IaSessionService
from ewoa.ia.services.sql_safety_service import IaSqlSafetyService
from ewoa.users.tests.factories import UserFactory

# pylint: disable=no-member



def _quota_status() -> IaQuotaStatus:
    return IaQuotaStatus(
        habilitado=True,
        limite_mensual=50,
        consumo_periodo=1,
        disponibles=49,
        bloqueado=False,
        mensaje="",
        vigencia_hasta=None,
        fuente_limite="test",
    )


def _require_sql_user_confirmation(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.chat_orchestrator_service.settings.IA_SQL_REQUIRES_USER_CONFIRMATION",
        True,
    )


def _stub_common_dependencies(monkeypatch):
    status = _quota_status()
    monkeypatch.setattr(
        IaAccessService, "assert_puede_usar_agente", staticmethod(lambda user: None)
    )
    monkeypatch.setattr(
        IaAccessService, "get_contexto_negocio", staticmethod(lambda: "Contexto ERP")
    )
    monkeypatch.setattr(
        IaQuotaService,
        "assert_cupo_disponible",
        classmethod(lambda cls, user: status),
    )
    monkeypatch.setattr(
        IaQuotaService,
        "obtener_estado",
        classmethod(lambda cls, *, user: status),
    )
    monkeypatch.setattr(
        IaDashboardContextService,
        "build_snapshot",
        staticmethod(lambda: {"ventas_kpi": {"hoy": 125000}}),
    )
    monkeypatch.setattr(
        orchestrator_module, "resolve_tenant_db_alias", lambda user: "default"
    )


def _crear_conversacion(user, modulo=IaModuloActivo.INVENTARIO):
    data = IaSessionService.crear_conversacion(user, modulo_activo=modulo)
    return IaConversacion.objects.get(pk=data["data"]["id"])


@pytest.mark.django_db
def test_procesar_mensaje_texto_guarda_historial_y_auditoria(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    captured = {}
    user = UserFactory()
    conversacion = _crear_conversacion(user)

    def fake_interpret(
        _cls,
        *,
        pregunta,
        session_id,
        empresa_id,
        contexto_negocio,
        modulo_activo,
        historial,
        depth=0,
        **_kwargs,
    ):
        captured["payload"] = {
            "pregunta": pregunta,
            "session_id": session_id,
            "empresa_id": empresa_id,
            "contexto_negocio": contexto_negocio,
            "modulo_activo": modulo_activo,
            "historial": historial,
        }
        return {"type": "text", "message": "Respuesta IA"}

    monkeypatch.setattr(IaMicroserviceClient, "interpret", classmethod(fake_interpret))

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Cuales son mis ventas de hoy?",
    )

    assert captured["payload"]["modulo_activo"] == IaModuloActivo.INVENTARIO
    ctx = captured["payload"]["contexto_negocio"]
    assert ctx.startswith("Contexto ERP")
    assert "crear_tercero:" in ctx
    assert captured["payload"]["session_id"] == conversacion.id
    assert captured["payload"]["empresa_id"] == user.empresa_id
    assert captured["payload"]["historial"][-1]["contenido"] == "Cuales son mis ventas de hoy?"
    assert IaMensaje.objects.filter(conversacion=conversacion).count() == 2

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.contenido == "Respuesta IA"
    assert mensaje.metadata["type"] == "text"

    auditoria = IaConsultaAuditoria.objects.get(conversacion=conversacion)
    assert auditoria.action_type == IaActionType.CHAT
    assert auditoria.resultado_resumen == "Respuesta IA"
    assert result["data"]["mensaje"]["contenido"] == "Respuesta IA"


@pytest.mark.django_db
def test_procesar_mensaje_query_con_confirmacion_guarda_sql_pendiente(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    _require_sql_user_confirmation(monkeypatch)
    user = UserFactory()
    conversacion = _crear_conversacion(user)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "query",
                "sql": "SELECT 1",
                "requires_confirmation": True,
                "message": "Confirma la consulta",
            }
        ),
    )
    monkeypatch.setattr(IaSqlSafetyService, "validate", staticmethod(lambda sql: None))

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Dame el top de productos",
    )

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.contenido == "Confirma la consulta"
    assert mensaje.metadata["type"] == "query"
    assert mensaje.metadata["sql_propuesto"] == "SELECT 1"
    assert mensaje.metadata["requires_confirmation"] is True
    assert IaConsultaAuditoria.objects.filter(conversacion=conversacion).count() == 0
    assert result["data"]["mensaje"]["metadata"]["sql_propuesto"] == "SELECT 1"


@pytest.mark.django_db
def test_procesar_mensaje_rechaza_confirmacion_si_sql_no_coincide(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    _require_sql_user_confirmation(monkeypatch)
    user = UserFactory()
    conversacion = _crear_conversacion(user)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "query",
                "sql": "SELECT 1",
                "requires_confirmation": True,
                "message": "Confirma la consulta",
            }
        ),
    )
    monkeypatch.setattr(IaSqlSafetyService, "validate", staticmethod(lambda sql: None))

    IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Dame el top de productos",
    )

    with pytest.raises(IaConfirmacionSqlInvalidaError):
        IaChatOrchestratorService.procesar_mensaje(
            user,
            conversacion.id,
            pregunta="",
            confirmar_sql=True,
            sql_propuesto="SELECT 2",
        )

    mensajes = list(IaMensaje.objects.filter(conversacion=conversacion).order_by("id"))
    assert mensajes[-1].metadata["sql_propuesto"] == "SELECT 1"
    assert IaConsultaAuditoria.objects.filter(conversacion=conversacion).count() == 0


@pytest.mark.django_db
def test_procesar_mensaje_query_ejecuta_y_registra_auditoria(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    user = UserFactory()
    conversacion = _crear_conversacion(user)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "query",
                "sql": "SELECT total FROM resumen_ventas",
                "requires_confirmation": False,
            }
        ),
    )
    monkeypatch.setattr(IaSqlSafetyService, "validate", staticmethod(lambda sql: None))
    monkeypatch.setattr(
        IaReadonlyQueryService,
        "execute",
        staticmethod(
            lambda user, sql: {
                "sql": sql,
                "columnas": ["total"],
                "filas": [[125000]],
                "total_filas": 1,
            }
        ),
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_query",
        classmethod(
            lambda _cls, **kwargs: {"type": "text", "message": "Vendiste 125000"}
        ),
    )

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Cuanto vendi hoy?",
    )

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.contenido == "Vendiste 125000"
    assert mensaje.metadata["type"] == "query"
    assert mensaje.metadata["query_result"]["total_filas"] == 1

    auditoria = IaConsultaAuditoria.objects.get(conversacion=conversacion)
    assert auditoria.action_type == IaActionType.SQL
    assert auditoria.sql_ejecutado == "SELECT total FROM resumen_ventas"
    assert auditoria.filas_devueltas == 1
    assert result["data"]["mensaje"]["contenido"] == "Vendiste 125000"
    assert result["data"]["cupo"]["consumo_periodo"] >= 1


@pytest.mark.django_db
def test_procesar_mensaje_query_cupo_usa_misma_bd_que_auditoria(monkeypatch):
    """Tras SQL ejecutado, el chip cupo debe reflejar la auditoría (no quedarse en 0)."""
    monkeypatch.setattr(
        IaAccessService, "assert_puede_usar_agente", staticmethod(lambda user: None)
    )
    monkeypatch.setattr(
        IaAccessService, "get_contexto_negocio", staticmethod(lambda: "Contexto ERP")
    )
    monkeypatch.setattr(
        IaQuotaService,
        "assert_cupo_disponible",
        classmethod(lambda cls, user: IaQuotaService.obtener_estado(user=user)),
    )
    user = UserFactory()
    conversacion = _crear_conversacion(user)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "query",
                "sql": "SELECT id FROM inp_producto LIMIT 1",
                "requires_confirmation": False,
            }
        ),
    )
    monkeypatch.setattr(IaSqlSafetyService, "validate", staticmethod(lambda sql: None))
    monkeypatch.setattr(
        IaReadonlyQueryService,
        "execute",
        staticmethod(
            lambda user, sql: {
                "sql": sql,
                "columnas": ["id"],
                "filas": [[1]],
                "total_filas": 1,
            }
        ),
    )
    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_query",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "text",
                "message": "Encontré 1 producto.",
                "intent": "clarify",
            }
        ),
    )

    assert IaQuotaService.consumo_mes_actual(user=user) == 0

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="busca holanena",
    )

    assert IaConsultaAuditoria.objects.filter(conversacion=conversacion).count() == 1
    assert IaQuotaService.consumo_mes_actual(user=user) == 1
    assert result["data"]["cupo"]["consumo_periodo"] == 1


@pytest.mark.django_db
def test_procesar_mensaje_dashboard_action_continua_hasta_texto(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    captured = {}
    user = UserFactory()
    conversacion = _crear_conversacion(user, modulo=IaModuloActivo.INVENTARIO)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "action",
                "action_name": "dashboard_summary",
                "params": {"indicadores": ["ventas_kpi"]},
            }
        ),
    )
    monkeypatch.setattr(
        IaActionService,
        "resolve",
        classmethod(
            lambda _cls, **kwargs: IaActionResolution(
                action_name="dashboard_summary",
                description="Resumen dashboard",
                endpoint="",
                method="LOCAL",
                handler="dashboard_summary",
                category="dashboard",
                continue_with_microservice=True,
                required_params=[],
                optional_params=["indicadores", "modulo_activo"],
                provided_params={
                    "indicadores": ["ventas_kpi"],
                    "modulo_activo": IaModuloActivo.INVENTARIO,
                },
                missing_params=[],
                execute_when_complete=True,
                executed=True,
                result={"dashboard_snapshot": {"ventas_kpi": {"hoy": 125000}}},
                result_message="Contexto dashboard obtenido correctamente.",
            )
        ),
    )

    def fake_continue_after_action(_cls, **kwargs):
        captured["continue_after_action"] = kwargs
        return {"type": "text", "message": "Ventas hoy 125000"}

    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_action",
        classmethod(fake_continue_after_action),
    )

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Como van las ventas de hoy?",
    )

    assert captured["continue_after_action"]["session_id"] == conversacion.id
    assert captured["continue_after_action"]["empresa_id"] == user.empresa_id
    assert captured["continue_after_action"]["action_name"] == "dashboard_summary"
    assert (
        captured["continue_after_action"]["result"]["dashboard_snapshot"]["ventas_kpi"][
            "hoy"
        ]
        == 125000
    )

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.contenido == "Ventas hoy 125000"
    assert mensaje.metadata == {
        "type": "action",
        "action_name": "dashboard_summary",
        "category": "dashboard",
    }

    auditoria = IaConsultaAuditoria.objects.filter(conversacion=conversacion).latest(
        "id"
    )
    assert auditoria.action_type == IaActionType.DASHBOARD
    assert auditoria.resultado_resumen == "Ventas hoy 125000"
    assert result["data"]["mensaje"]["contenido"] == "Ventas hoy 125000"


@pytest.mark.django_db
def test_procesar_mensaje_report_action_continua_hasta_texto(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    captured = {}
    user = UserFactory()
    conversacion = _crear_conversacion(user, modulo=IaModuloActivo.REPORTES)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "action",
                "action_name": "inventario_resumen_ventas_pdf",
                "params": {
                    "fecha_desde": "2026-05-01",
                    "fecha_hasta": "2026-05-25",
                    "tipos_documento": "1,2,3",
                },
            }
        ),
    )
    monkeypatch.setattr(
        IaActionService,
        "resolve",
        classmethod(
            lambda _cls, **kwargs: IaActionResolution(
                action_name="inventario_resumen_ventas_pdf",
                description="Resumen de ventas PDF",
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
        ),
    )

    def fake_continue_after_action(_cls, **kwargs):
        captured["continue_after_action"] = kwargs
        return {"type": "text", "message": "Reporte enviado al usuario"}

    monkeypatch.setattr(
        IaMicroserviceClient,
        "continue_after_action",
        classmethod(fake_continue_after_action),
    )

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Genera el resumen de ventas",
    )

    assert captured["continue_after_action"]["session_id"] == conversacion.id
    assert captured["continue_after_action"]["empresa_id"] == user.empresa_id
    assert (
        captured["continue_after_action"]["action_name"]
        == "inventario_resumen_ventas_pdf"
    )
    assert (
        captured["continue_after_action"]["result"]["report_status"]
        == "generated_and_delivered"
    )

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.contenido == "Reporte enviado al usuario"
    assert mensaje.metadata == {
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

    auditoria = IaConsultaAuditoria.objects.filter(conversacion=conversacion).latest(
        "id"
    )
    assert auditoria.action_type == IaActionType.REPORT
    assert auditoria.resultado_resumen == "Reporte enviado al usuario"
    assert result["data"]["mensaje"]["contenido"] == "Reporte enviado al usuario"


@pytest.mark.django_db
def test_procesar_mensaje_action_con_parametros_faltantes_guarda_metadata(monkeypatch):
    _stub_common_dependencies(monkeypatch)
    user = UserFactory()
    conversacion = _crear_conversacion(user, modulo=IaModuloActivo.REPORTES)

    monkeypatch.setattr(
        IaMicroserviceClient,
        "interpret",
        classmethod(
            lambda _cls, **kwargs: {
                "type": "action",
                "action_name": "inventario_resumen_ventas_pdf",
                "params": {"fecha_desde": "2026-05-01"},
            }
        ),
    )
    monkeypatch.setattr(
        IaActionService,
        "resolve",
        classmethod(
            lambda _cls, **kwargs: IaActionResolution(
                action_name="inventario_resumen_ventas_pdf",
                description="Resumen de ventas",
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
        ),
    )

    result = IaChatOrchestratorService.procesar_mensaje(
        user,
        conversacion.id,
        pregunta="Genera el resumen de ventas",
    )

    mensaje = (
        IaMensaje.objects.filter(conversacion=conversacion).order_by("-id").first()
    )
    assert mensaje.metadata == {
        "type": "action",
        "action_name": "inventario_resumen_ventas_pdf",
        "category": "report",
        "missing_params": ["fecha_hasta"],
    }

    auditoria = IaConsultaAuditoria.objects.get(conversacion=conversacion)
    assert auditoria.action_type == IaActionType.REPORT
    assert auditoria.metadata["missing_params"] == ["fecha_hasta"]
    contenido = result["data"]["mensaje"]["contenido"]
    assert "inventario_resumen_ventas_pdf" not in contenido
    assert "fecha_hasta" not in contenido
    assert "fecha final del periodo" in contenido
