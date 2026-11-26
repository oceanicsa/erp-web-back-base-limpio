"""Pruebas del endpoint POST /api/cxp/saldos/verificar."""

from unittest.mock import Mock

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.views.verificacion_saldos_cxp import VerificacionSaldosCxpView
from ewoa.users.tests.factories import UserFactory


def _grant_change_documentocxp(user):
    perm = Permission.objects.get(
        codename="change_documentocxp",
        content_type__app_label="cxp",
        content_type__model="documentocxp",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_view_verificacion_saldos_ok(monkeypatch):
    user = UserFactory()
    _grant_change_documentocxp(user)

    execute_mock = Mock(
        return_value={
            "message": "Verificación realizada",
            "data": [{"obligacion": 10}],
        }
    )
    monkeypatch.setattr(
        "ewoa.cxp.views.verificacion_saldos_cxp.VerificacionSaldosCxpService.ejecutar",
        execute_mock,
    )

    request = APIRequestFactory().post(
        "/api/cxp/saldos/verificar/",
        {"anio": 2026, "mes": 4, "corregir_saldos": True},
        format="json",
    )
    request.user = user

    response = VerificacionSaldosCxpView.as_view()(request)
    assert response.status_code == 200
    assert response.data["message"] == "Verificación realizada"
    execute_mock.assert_called_once()
    call_kwargs = execute_mock.call_args.kwargs
    assert call_kwargs["user"] == user
    assert call_kwargs["data"]["anio"] == 2026


@pytest.mark.django_db
def test_view_verificacion_saldos_retorna_cxperror(monkeypatch):
    user = UserFactory()
    _grant_change_documentocxp(user)

    err = CxpError(
        code="CXP_VER_007",
        message="El mes debe estar entre 1 y 12.",
        solution="Selecciona un mes válido.",
        field="mes",
    )

    def _raise(*_args, **_kwargs):
        raise err

    monkeypatch.setattr(
        "ewoa.cxp.views.verificacion_saldos_cxp.VerificacionSaldosCxpService.ejecutar",
        _raise,
    )

    request = APIRequestFactory().post(
        "/api/cxp/saldos/verificar/",
        {"anio": 2026, "mes": 13, "corregir_saldos": False},
        format="json",
    )
    request.user = user

    response = VerificacionSaldosCxpView.as_view()(request)
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "CXP_VER_007"
