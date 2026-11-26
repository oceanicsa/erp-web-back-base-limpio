import pytest
from unittest.mock import patch

from ewoa.ia.errors.errores_ia import (
    IaInformeAnalisisInvalidoError,
    IaInformeIaCupoAgotadoError,
)
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.ia.models.informe_insight import IaInformeInsight
from ewoa.ia.services.informe_insight_service import (
    INSIGHT_HISTORIAL_MAX,
    IaInformeInsightService,
)
from ewoa.users.tests.factories import UserFactory


def _auditoria_reserva(user):
    return IaConsultaAuditoria.objects.create(
        usuario=user,
        canal=IaCanal.ERP,
        action_type=IaActionType.INFORME_ANALISIS,
        pregunta="reserva test",
        metadata={"counts_for_quota": True},
    )


@pytest.mark.django_db
def test_generar_analisis_guarda_insight_y_auditoria():
    user = UserFactory()
    datos = {
        "columnas": ["producto", "total"],
        "filas": [["A", 100]],
        "totales": {"total": 100},
        "texto_resumen": "Producto A: 100",
    }
    capturado = {}

    def fake_analyze_report(**kwargs):
        capturado.update(kwargs)
        return {
            "retroalimentacion": "Ventas concentradas.",
            "acciones": ["Revisar stock"],
            "resumen_corto": "Resumen copiable",
        }

    with patch.object(
        IaInformeInsightService,
        "_sanitizar_datos",
        return_value=datos,
    ), patch(
        "ewoa.ia.services.informe_insight_service.IaMicroserviceClient.analyze_report",
        side_effect=fake_analyze_report,
    ), patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService.assert_puede_usar_agente",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService"
        ".reservar_cupo_atomico",
    ) as mock_reserva, patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService.liberar_reserva",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService.obtener_estado",
    ) as mock_cupo:
        mock_reserva.side_effect = lambda u, **kw: _auditoria_reserva(u)
        mock_cupo.return_value = type(
            "S",
            (),
            {
                "limite_mensual": 10,
                "consumo_periodo": 1,
                "disponibles": 9,
                "bloqueado": False,
                "mensaje": "",
                "consumo_periodo_inicio": "2026-10-01",
                "proxima_renovacion": "2026-11-01",
                "fuente_limite": "test",
            },
        )()
        result = IaInformeInsightService.generar_analisis(
            user=user,
            informe_codigo="resumen_ventas",
            informe_titulo="Resumen ventas",
            modulo_activo="reportes",
            filtros={"fecha_desde": "2026-01-01"},
            datos=datos,
        )

    assert result["insight"]["retroalimentacion"] == "Ventas concentradas."
    texto = capturado["datos"]["texto_resumen"]
    assert "=== INSTRUCCIONES PARA EL MODELO ===" in texto
    assert "Producto A: 100" in texto
    assert capturado["directrices_analisis"].startswith("=== INSTRUCCIONES")
    assert IaInformeInsight.objects.filter(usuario=user).count() == 1
    audit = IaConsultaAuditoria.objects.filter(usuario=user).latest("id")
    assert audit.action_type == IaActionType.INFORME_ANALISIS
    assert audit.metadata["counts_for_quota"] is True


@pytest.mark.django_db
def test_historial_maximo_diez():
    user = UserFactory()
    for i in range(INSIGHT_HISTORIAL_MAX + 3):
        IaInformeInsight.objects.create(
            usuario=user,
            informe_codigo=f"code_{i}",
            informe_titulo=f"T {i}",
            retroalimentacion="x",
            acciones=[],
        )
    IaInformeInsightService._recortar_historial(user=user)
    assert IaInformeInsight.objects.filter(usuario=user).count() == INSIGHT_HISTORIAL_MAX


@pytest.mark.django_db
def test_datos_vacios_rechazados():
    user = UserFactory()
    with patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService.assert_puede_usar_agente",
    ):
        with pytest.raises(IaInformeAnalisisInvalidoError):
            IaInformeInsightService.generar_analisis(
                user=user,
                informe_codigo="x",
                informe_titulo="Y",
                modulo_activo="reportes",
                filtros={},
                datos={"filas": []},
            )


@pytest.mark.django_db
def test_falta_codigo_o_titulo():
    user = UserFactory()
    with patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService"
        ".assert_puede_usar_agente",
    ):
        with pytest.raises(IaInformeAnalisisInvalidoError):
            IaInformeInsightService.generar_analisis(
                user=user,
                informe_codigo="",
                informe_titulo="T",
                modulo_activo="reportes",
                filtros={},
                datos={"texto_resumen": "x"},
            )


@pytest.mark.django_db
def test_texto_resumen_sin_filas_genera():
    user = UserFactory()
    with patch(
        "ewoa.ia.services.informe_insight_service.IaMicroserviceClient.analyze_report",
        return_value={
            "retroalimentacion": "Sin datos.",
            "acciones": [],
            "resumen_corto": "Vacío",
        },
    ) as mock_analyze, patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService"
        ".assert_puede_usar_agente",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService"
        ".reservar_cupo_atomico",
    ) as mock_reserva, patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService.liberar_reserva",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService.obtener_estado",
    ) as mock_cupo:
        mock_reserva.side_effect = lambda u, **kw: _auditoria_reserva(u)
        mock_cupo.return_value = type(
            "S",
            (),
            {
                "limite_mensual": 10,
                "consumo_periodo": 0,
                "disponibles": 10,
                "bloqueado": False,
                "mensaje": "",
                "consumo_periodo_inicio": "2026-10-01",
                "proxima_renovacion": "2026-11-01",
                "fuente_limite": "test",
            },
        )()
        IaInformeInsightService.generar_analisis(
            user=user,
            informe_codigo="r",
            informe_titulo="R",
            modulo_activo="reportes",
            filtros={"fecha_desde": "2026-01-01"},
            datos={"texto_resumen": "No hay filas"},
            filtros_resumen="Enero 2026",
        )
    mock_analyze.assert_called_once()
    assert mock_analyze.call_args.kwargs["filtros_resumen"] == "Enero 2026"


@pytest.mark.django_db
def test_listar_historial_max_diez():
    user = UserFactory()
    for i in range(12):
        IaInformeInsight.objects.create(
            usuario=user,
            informe_codigo=f"c{i}",
            informe_titulo=f"T{i}",
            retroalimentacion="x",
            acciones=[],
        )
    items = IaInformeInsightService.listar_historial(user=user)
    assert len(items) == INSIGHT_HISTORIAL_MAX


@pytest.mark.django_db
def test_cupo_agotado_no_genera():
    user = UserFactory()
    with patch(
        "ewoa.ia.services.informe_insight_service.IaAccessService.assert_puede_usar_agente",
    ), patch(
        "ewoa.ia.services.informe_insight_service.InformeIaQuotaService"
        ".reservar_cupo_atomico",
        side_effect=IaInformeIaCupoAgotadoError(),
    ):
        with pytest.raises(IaInformeIaCupoAgotadoError):
            IaInformeInsightService.generar_analisis(
                user=user,
                informe_codigo="x",
                informe_titulo="Y",
                modulo_activo="reportes",
                filtros={},
                datos={"texto_resumen": "datos"},
            )
