"""Permisos de plan en TipoDocumentoViewSet: lectura sin plan activo."""

from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.inventory.views.tipo_documento import TipoDocumentoViewSet


def _permissions_for_method(method: str):
    factory = APIRequestFactory()
    view = TipoDocumentoViewSet()
    view.action = "list"
    wsgi = factory.generic(method, "/api/tipo-documento/")
    view.request = Request(wsgi)
    return view.get_permissions()


def test_lectura_tipo_documento_sin_exigir_plan_activo():
    for method in ("GET", "HEAD", "OPTIONS"):
        perms = _permissions_for_method(method)
        assert not any(isinstance(p, PlanActivoPermission) for p in perms)
        assert not any(
            isinstance(p, RequireModuloFacturacionPermission) for p in perms
        )


def test_escritura_tipo_documento_exige_plan_y_modulo_facturacion():
    perms = _permissions_for_method("POST")
    assert any(isinstance(p, PlanActivoPermission) for p in perms)
    assert any(isinstance(p, RequireModuloFacturacionPermission) for p in perms)