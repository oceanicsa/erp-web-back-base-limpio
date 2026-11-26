"""Bloqueo de pagar documentos con plan en mora o inactivo."""

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from ewoa.core.exceptions import PlanValidationError
from ewoa.core.services.plan_admin_service import ESTADO_RENOVACION_ACTIVO
from ewoa.core.services.plan_validator import ensure_document_payment_allowed

User = get_user_model()


def _admin_payload(*, estado, fecha_expiracion):
    return {
        "estado_renovacion": estado,
        "plan_suscripcion": {
            "fecha_expiracion": fecha_expiracion.isoformat(),
            "is_trial": False,
        },
    }


@pytest.mark.django_db
def test_pagar_bloqueado_si_fecha_vencida_estado_activo():
    user = User.objects.create_user(
        username="mora_pay_user",
        email="mora@test.com",
        password="x",
        empresa_id=13,
    )
    hoy = date.today()
    payload = _admin_payload(
        estado=ESTADO_RENOVACION_ACTIVO,
        fecha_expiracion=hoy - timedelta(days=1),
    )
    with patch(
        "ewoa.core.services.plan_validator.get_plan_suscripcion_from_admin",
        return_value=payload,
    ):
        with pytest.raises(PlanValidationError):
            ensure_document_payment_allowed(user)


@pytest.mark.django_db
def test_pagar_permitido_si_renovacion_vigente():
    user = User.objects.create_user(
        username="ok_pay_user",
        email="ok@test.com",
        password="x",
        empresa_id=13,
    )
    hoy = date.today()
    payload = _admin_payload(
        estado=ESTADO_RENOVACION_ACTIVO,
        fecha_expiracion=hoy + timedelta(days=10),
    )
    with patch(
        "ewoa.core.services.plan_validator.get_plan_suscripcion_from_admin",
        return_value=payload,
    ):
        ensure_document_payment_allowed(user)


@pytest.mark.django_db
def test_pagar_bloqueado_si_estado_expirado():
    user = User.objects.create_user(
        username="exp_pay_user",
        email="exp@test.com",
        password="x",
        empresa_id=13,
    )
    hoy = date.today()
    payload = _admin_payload(estado=2, fecha_expiracion=hoy - timedelta(days=1))
    with patch(
        "ewoa.core.services.plan_validator.get_plan_suscripcion_from_admin",
        return_value=payload,
    ):
        with pytest.raises(PlanValidationError):
            ensure_document_payment_allowed(user)