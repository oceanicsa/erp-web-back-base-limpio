"""Tests de cupo mensual OceanicIA."""

import pytest
from django.utils import timezone

from ewoa.ia.models.auditoria import IaActionType, IaConsultaAuditoria
from ewoa.ia.services.quota_service import IaQuotaService
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_consumo_cuenta_texto_sql_y_creacion():
    user = UserFactory()
    assert IaQuotaService.consumo_mes_actual(user=user) == 0

    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.CHAT,
        pregunta="hola",
        metadata={"type": "text", "counts_for_quota": True},
    )
    assert IaQuotaService.consumo_mes_actual(user=user) == 1

    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.SQL,
        pregunta="listar iva",
        sql_ejecutado="SELECT 1",
        metadata={"type": "query", "counts_for_quota": True},
    )
    assert IaQuotaService.consumo_mes_actual(user=user) == 2

    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.DOCUMENTO,
        pregunta="confirmar tercero",
        metadata={
            "type": "action",
            "status": "created",
            "counts_for_quota": True,
            "action_name": "crear_tercero",
        },
    )
    assert IaQuotaService.consumo_mes_actual(user=user) == 3


@pytest.mark.django_db
def test_consumo_excluye_preview_y_errores_retryable():
    user = UserFactory()

    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.CHAT,
        pregunta="preview",
        metadata={
            "type": "action",
            "status": "pending_confirmation",
            "requires_confirmation": True,
            "counts_for_quota": False,
        },
    )
    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.CHAT,
        pregunta="error fk",
        error_message="tarifa invalida",
        metadata={"counts_for_quota": False, "retryable": True},
    )
    assert IaQuotaService.consumo_mes_actual(user=user) == 0


@pytest.mark.django_db
def test_obtener_estado_refleja_consumo(user=None):
    user = UserFactory()
    IaConsultaAuditoria.objects.create(
        usuario=user,
        action_type=IaActionType.DOCUMENTO,
        pregunta="crear",
        metadata={"status": "created", "counts_for_quota": True},
    )
    estado = IaQuotaService.obtener_estado(user=user)
    assert estado.consumo_periodo >= 1
