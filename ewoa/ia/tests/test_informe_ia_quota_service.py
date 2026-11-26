"""Cupo mensual análisis IA informes (independiente OceanicIA)."""

from datetime import date
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.ia.errors.errores_ia import (
    IaInformeIaCupoAgotadoError,
    IaInformeIaNoHabilitadoError,
)
from ewoa.ia.models.auditoria import IaActionType, IaConsultaAuditoria
from ewoa.ia.services.informe_ia_admin_config_service import InformeIaAdminConfig
from ewoa.ia.services.informe_ia_quota_service import (
    InformeIaQuotaService,
    _inicio_mes_calendario,
    _proxima_renovacion_calendario,
)
from ewoa.users.tests.factories import UserFactory


def test_calendario_inicio_y_proxima_renovacion():
    ref = date(2026, 10, 15)
    assert _inicio_mes_calendario(ref) == date(2026, 10, 1)
    assert _proxima_renovacion_calendario(ref) == date(2026, 11, 1)
    assert _proxima_renovacion_calendario(date(2026, 12, 5)) == date(2027, 1, 1)


@pytest.mark.django_db
def test_consumo_mes_solo_informe_analisis():
    user = UserFactory()
    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.INFORME_ANALISIS,
        metadata={"counts_for_quota": True},
    )
    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.CHAT,
        metadata={"counts_for_quota": True},
    )
    assert InformeIaQuotaService.consumo_mes_actual(user=user) == 1


@pytest.mark.django_db
def test_obtener_estado_cupo_agotado():
    user = UserFactory()
    cfg = InformeIaAdminConfig(activo=True, limite_mensual=1, fuente="test")
    with patch.object(
        InformeIaQuotaService,
        "consumo_mes_actual",
        return_value=1,
    ), patch(
        "ewoa.ia.services.informe_ia_quota_service.InformeIaAdminConfigService"
        ".obtener_config",
        return_value=cfg,
    ):
        estado = InformeIaQuotaService.obtener_estado(user=user)
    assert estado.bloqueado is True
    assert estado.disponibles == 0


@pytest.mark.django_db
def test_assert_cupo_ia_017():
    user = UserFactory()
    cfg = InformeIaAdminConfig(activo=True, limite_mensual=0, fuente="test")
    with patch(
        "ewoa.ia.services.informe_ia_quota_service.InformeIaAdminConfigService"
        ".obtener_config",
        return_value=cfg,
    ), patch.object(InformeIaQuotaService, "consumo_mes_actual", return_value=0):
        with pytest.raises(IaInformeIaCupoAgotadoError) as exc:
            InformeIaQuotaService.assert_cupo_disponible(user=user)
    assert exc.value.detail["errors"][0]["code"] == "IA_017"


@pytest.mark.django_db
def test_assert_cupo_ia_018_modulo_off():
    user = UserFactory()
    cfg = InformeIaAdminConfig(activo=False, limite_mensual=10, fuente="test")
    with patch(
        "ewoa.ia.services.informe_ia_quota_service.InformeIaAdminConfigService"
        ".obtener_config",
        return_value=cfg,
    ):
        with pytest.raises(IaInformeIaNoHabilitadoError) as exc:
            InformeIaQuotaService.assert_cupo_disponible(user=user)
    assert exc.value.detail["errors"][0]["code"] == "IA_018"


@pytest.mark.django_db
def test_estado_desde_admin_api():
    user = UserFactory()
    user.empresa_id = 99
    admin_payload = {
        "informe_ia_activo": True,
        "informe_ia_limite_mensual": 10,
        "consumo_periodo": 3,
        "disponibles": 7,
        "bloqueado": False,
        "consumo_periodo_inicio": "2026-10-01",
        "proxima_renovacion": "2026-11-01",
    }
    with patch.object(user, "empresa_id", 99), patch(
        "ewoa.ia.services.informe_ia_quota_service.get_empresa_informe_ia_cupo",
        return_value=admin_payload,
    ):
        estado = InformeIaQuotaService.obtener_estado_desde_admin_api(user=user)
    assert estado.fuente_limite == "admin_api"
    assert estado.disponibles == 7
    assert estado.consumo_periodo == 3


@pytest.mark.django_db
def test_estado_sin_empresa_usa_local():
    user = UserFactory(empresa_id=None)
    with patch.object(
        InformeIaQuotaService, "obtener_estado", return_value="local"
    ) as mock_local:
        out = InformeIaQuotaService.obtener_estado_desde_admin_api(user=user)
    assert out == "local"
    mock_local.assert_called_once()
