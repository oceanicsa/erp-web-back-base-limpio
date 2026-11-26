"""
Tests autenticación API integraciones.
"""

from __future__ import annotations

import time

import pytest
from django.test import RequestFactory

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.core.services.plan_admin_service import ESTADO_RENOVACION_INACTIVO
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.constants import SCOPE_DOCUMENTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionAuthError,
    IntegracionRenovacionError,
)
from ewoa.integraciones.services.autenticacion_service import (
    IntegracionAutenticacionService,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.secret_util import material_firma_request

pytestmark = pytest.mark.django_db


def test_autenticar_firma_cliente_firma_invalida():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Auth",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    factory = RequestFactory()
    body = b"[]"
    ts = str(int(time.time()))
    request = factory.post(
        "/api/integraciones/documentos/",
        data=body,
        content_type="application/json",
        HTTP_X_CLIENT_ID=creado["cliente"].client_id,
        HTTP_X_TIMESTAMP=ts,
        HTTP_X_FIRMA="firma-mala",
    )
    with pytest.raises(IntegracionAuthError):
        IntegracionAutenticacionService.autenticar_firma_cliente(
            request,
            body_bytes=body,
            ruta_firma="/api/integraciones/documentos/",
            scope_requerido=SCOPE_DOCUMENTOS_CREAR,
        )


def test_autenticar_firma_cliente_ok():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Auth ok",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    secret = creado["client_secret"]
    body = b"[]"
    ts = str(int(time.time()))
    ruta = "/api/integraciones/documentos/"
    firma = generar_firma_oc(material_firma_request(ts, body, ruta), secret)
    factory = RequestFactory()
    request = factory.post(
        ruta,
        data=body,
        content_type="application/json",
        HTTP_X_CLIENT_ID=creado["cliente"].client_id,
        HTTP_X_TIMESTAMP=ts,
        HTTP_X_FIRMA=firma,
    )
    ctx = IntegracionAutenticacionService.autenticar_firma_cliente(
        request,
        body_bytes=body,
        ruta_firma=ruta,
        scope_requerido=SCOPE_DOCUMENTOS_CREAR,
    )
    assert ctx.empresa.id == empresa.id


def test_autenticar_firma_cliente_plan_inactivo(mocker):
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Auth inactivo",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    mocker.patch(
        "ewoa.integraciones.services.autenticacion_service."
        "get_plan_suscripcion_from_admin",
        return_value={"plan_suscripcion": {"estado": ESTADO_RENOVACION_INACTIVO}},
    )
    secret = creado["client_secret"]
    body = b"[]"
    ts = str(int(time.time()))
    ruta = "/api/integraciones/documentos/"
    firma = generar_firma_oc(material_firma_request(ts, body, ruta), secret)
    factory = RequestFactory()
    request = factory.post(
        ruta,
        data=body,
        content_type="application/json",
        HTTP_X_CLIENT_ID=creado["cliente"].client_id,
        HTTP_X_TIMESTAMP=ts,
        HTTP_X_FIRMA=firma,
    )
    with pytest.raises(IntegracionRenovacionError):
        IntegracionAutenticacionService.autenticar_firma_cliente(
            request,
            body_bytes=body,
            ruta_firma=ruta,
            scope_requerido=SCOPE_DOCUMENTOS_CREAR,
        )


def test_bind_tenant_integracion_mapea_fallo_bd(mocker):
    from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
    from ewoa.integraciones.services.tenant_ejecucion import bind_tenant_integracion

    empresa = SuscriptorEmpresaFactory()
    mocker.patch(
        "ewoa.integraciones.services.tenant_ejecucion.bind_tenant_context_for_empresa",
        side_effect=ValueError("sin alias tenant"),
    )
    with pytest.raises(IntegracionNegocioError) as exc:
        bind_tenant_integracion(empresa)
    assert exc.value.code == "INTEGRACION_TENANT_BD"
