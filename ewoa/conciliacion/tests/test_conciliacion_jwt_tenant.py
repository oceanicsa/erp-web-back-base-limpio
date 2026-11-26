"""
El portal llama con Bearer JWT (sin cookie de sesión).
Tras autenticar debe enlazarse la BD del tenant (set_current_user).

docker compose -f testing.local.yml -p erp-web-back-dev exec -T django \
  pytest ewoa/conciliacion/tests/test_conciliacion_jwt_tenant.py -q --tb=short
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import jwt
import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIRequestFactory

from ewoa.conciliacion.authentication import ConciliacionJWTAuthentication
from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.tests.factories import UserFactory


def _token(user, secret: str = "test-secret-key-12345", **extra) -> str:
    ahora = timezone.now()
    payload = {
        "empresaId": user.empresa_id,
        "usuarioId": user.id,
        "nombreUsuario": "Test",
        "email": user.email,
        "nit": "900111222",
        "origen": "Erp-web",
        "iat": int(ahora.timestamp()),
        "exp": int((ahora + timedelta(hours=1)).timestamp()),
    }
    payload.update(extra)
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.mark.django_db
@override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
def test_jwt_portal_enlaza_tenant_sin_sesion():
    empresa = SuscriptorEmpresaFactory(nit="900111222", bd_schema="emp_test_conc")
    user = UserFactory(empresa=empresa)
    factory = APIRequestFactory()
    request = factory.get(
        "/api/conciliacion/auxiliar/",
        HTTP_AUTHORIZATION=f"Bearer {_token(user)}",
    )

    with patch(
        "ewoa.core.services.company_db_resolver.get_company_db_name",
        return_value=f"empresa_{empresa.id}",
    ):
        auth_user, payload = ConciliacionJWTAuthentication().authenticate(request)

    assert auth_user.id == user.id
    assert payload["empresaId"] == empresa.id
    assert get_current_empresa() is not None
    assert get_current_empresa().id == empresa.id
    assert get_current_db_name() == f"empresa_{empresa.id}"


@pytest.mark.django_db
@override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
def test_jwt_portal_expirado_lanza_error():
    empresa = SuscriptorEmpresaFactory(nit="900111222", bd_schema="emp_test_conc")
    user = UserFactory(empresa=empresa)
    ahora = timezone.now()
    token_exp = _token(user, exp=int((ahora - timedelta(hours=1)).timestamp()))

    factory = APIRequestFactory()
    request = factory.get(
        "/api/conciliacion/auxiliar/",
        HTTP_AUTHORIZATION=f"Bearer {token_exp}",
    )
    with pytest.raises(AuthenticationFailed) as exc:
        ConciliacionJWTAuthentication().authenticate(request)
    assert "expirado" in str(exc.value).lower()


@pytest.mark.django_db
@override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
def test_jwt_portal_sin_usuario_id_lanza_error():
    empresa = SuscriptorEmpresaFactory(nit="900111222", bd_schema="emp_test_conc")
    user = UserFactory(empresa=empresa)
    token_incompleto = _token(user, usuarioId=None)

    factory = APIRequestFactory()
    request = factory.get(
        "/api/conciliacion/auxiliar/",
        HTTP_AUTHORIZATION=f"Bearer {token_incompleto}",
    )
    with pytest.raises(AuthenticationFailed) as exc:
        ConciliacionJWTAuthentication().authenticate(request)
    assert "incompleto" in str(exc.value).lower()


@pytest.mark.django_db
@override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
def test_jwt_portal_usuario_inactivo_lanza_error():
    empresa = SuscriptorEmpresaFactory(nit="900111222", bd_schema="emp_test_conc")
    user = UserFactory(empresa=empresa, is_active=False)
    token_inactivo = _token(user)

    factory = APIRequestFactory()
    request = factory.get(
        "/api/conciliacion/auxiliar/",
        HTTP_AUTHORIZATION=f"Bearer {token_inactivo}",
    )
    with pytest.raises(AuthenticationFailed) as exc:
        ConciliacionJWTAuthentication().authenticate(request)
    assert "no válidos" in str(exc.value).lower()


@pytest.mark.django_db
@override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
def test_jwt_portal_origen_invalido_lanza_error():
    empresa = SuscriptorEmpresaFactory(nit="900111222", bd_schema="emp_test_conc")
    user = UserFactory(empresa=empresa)
    token_origen = _token(user, origen="Portal-Externo-No-Autorizado")

    factory = APIRequestFactory()
    request = factory.get(
        "/api/conciliacion/auxiliar/",
        HTTP_AUTHORIZATION=f"Bearer {token_origen}",
    )
    with pytest.raises(AuthenticationFailed) as exc:
        ConciliacionJWTAuthentication().authenticate(request)
    assert "origen no autorizado" in str(exc.value).lower()
