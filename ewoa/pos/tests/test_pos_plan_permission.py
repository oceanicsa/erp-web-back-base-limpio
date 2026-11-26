"""Escritura POS exige plan activo; lectura no."""

import pytest
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from ewoa.core.exceptions import PlanValidationError
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.core.services.plan_admin_service import ESTADO_RENOVACION_EXPIRADO
from ewoa.core.tests.test_plan_validator import _plan_dict, _request_with_plan
from ewoa.pos.views.documento import PosDocumentoViewSet
from ewoa.pos.views.item_documento import PosItemDocumentoViewSet


def _perms(view_cls, method: str, url: str):
    factory = APIRequestFactory()
    view = view_cls()
    view.action = "pagar" if method == "POST" else "retrieve"
    wsgi = factory.generic(method, url)
    view.request = Request(wsgi)
    return view.get_permissions()


def test_pos_documento_get_sin_plan_activo():
    perms = _perms(PosDocumentoViewSet, "GET", "/api/pos/documento/1/")
    assert not any(isinstance(p, PlanActivoPermission) for p in perms)


def test_pos_documento_post_pagar_exige_plan():
    perms = _perms(
        PosDocumentoViewSet,
        "POST",
        "/api/pos/documento/1/pagar/",
    )
    assert any(isinstance(p, PlanActivoPermission) for p in perms)
    assert any(isinstance(p, RequireModuloFacturacionPermission) for p in perms)


def test_pos_item_documento_post_exige_plan():
    perms = _perms(
        PosItemDocumentoViewSet,
        "POST",
        "/api/pos/item-documento/",
    )
    assert any(isinstance(p, PlanActivoPermission) for p in perms)


@pytest.mark.django_db
def test_pos_pagar_bloqueado_si_renovacion_expirada():
    plan = _plan_dict()
    plan["estado"] = ESTADO_RENOVACION_EXPIRADO
    django_request = _request_with_plan(plan=plan, user_empresa_id=1)
    factory = APIRequestFactory()
    wsgi = factory.post("/api/pos/documento/1/pagar/", {}, format="json")
    wsgi.session = django_request.session
    request = Request(wsgi)
    request.user = django_request.user
    view = PosDocumentoViewSet()
    view.action = "pagar"
    view.request = request
    view.format_kwarg = None
    with pytest.raises(PlanValidationError):
        view.check_permissions(request)