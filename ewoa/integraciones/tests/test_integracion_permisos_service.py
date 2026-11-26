"""
Alcances de credencial y permisos ERP del usuario de integración.
"""

from __future__ import annotations

import time

import pytest
from django.contrib.auth.models import Permission
from django.test import RequestFactory

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.constants import (
    OPERACION_RECIBOS_CAJA_CREAR,
    SCOPE_DOCUMENTOS_CREAR,
    SCOPE_RECIBOS_CAJA_CREAR,
)
from ewoa.integraciones.errors.errores_integracion import IntegracionPermisoError
from ewoa.integraciones.services.autenticacion_service import (
    IntegracionAutenticacionService,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.integracion_permisos_service import (
    asegurar_permisos_usuario_integracion,
    error_scope_credencial_faltante,
    permisos_erp_faltantes_para_operacion,
)
from ewoa.integraciones.services.secret_util import material_firma_request
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_error_scope_credencial_incluye_alcances_y_descripcion():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Sin recibos",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    cliente = creado["cliente"]
    err = error_scope_credencial_faltante(cliente, SCOPE_RECIBOS_CAJA_CREAR)
    assert err.code == "INTEGRACION_SCOPE"
    assert "No tiene permisos" in err.message
    assert SCOPE_RECIBOS_CAJA_CREAR in err.message
    assert "recibos de caja" in err.message
    data = err.to_dict()
    assert data["scope_requerido"] == SCOPE_RECIBOS_CAJA_CREAR
    assert SCOPE_DOCUMENTOS_CREAR in data["scopes_asignados"]


def test_autenticar_firma_cliente_scope_faltante():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Solo docs",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    secret = creado["client_secret"]
    body = b"[]"
    ts = str(int(time.time()))
    ruta = "/api/integraciones/entrada/recibos-caja/"
    firma = generar_firma_oc(material_firma_request(ts, body, ruta), secret)
    request = RequestFactory().post(
        ruta,
        data=body,
        content_type="application/json",
        HTTP_X_CLIENT_ID=creado["cliente"].client_id,
        HTTP_X_TIMESTAMP=ts,
        HTTP_X_FIRMA=firma,
    )
    with pytest.raises(IntegracionPermisoError) as excinfo:
        IntegracionAutenticacionService.autenticar_firma_cliente(
            request,
            body_bytes=body,
            ruta_firma=ruta,
            scope_requerido=SCOPE_RECIBOS_CAJA_CREAR,
        )
    assert excinfo.value.code == "INTEGRACION_SCOPE"
    assert (
        "scopes" in excinfo.value.message.lower() or "alcance" in excinfo.value.message
    )


def _sin_permiso_cxc(user):
    user.user_permissions.clear()


def _con_permiso_cxc(user):
    perm = Permission.objects.get(
        codename="add_recibocaja",
        content_type__app_label="cxc",
        content_type__model="recibocaja",
    )
    user.user_permissions.add(perm)


def test_permiso_erp_faltante_recibo():
    user = UserFactory()
    _sin_permiso_cxc(user)
    faltantes = permisos_erp_faltantes_para_operacion(
        user, OPERACION_RECIBOS_CAJA_CREAR
    )
    assert "cxc.add_recibocaja" in faltantes


def test_asegurar_permisos_usuario_integracion_lanza_claro():
    user = UserFactory()
    _sin_permiso_cxc(user)
    with pytest.raises(IntegracionPermisoError) as excinfo:
        asegurar_permisos_usuario_integracion(user, OPERACION_RECIBOS_CAJA_CREAR)
    assert excinfo.value.code == "INTEGRACION_PERMISO_USUARIO"
    assert "cxc.add_recibocaja" in excinfo.value.permisos_erp_requeridos
    assert excinfo.value.usuario_integracion_id == user.pk


def test_asegurar_permisos_ok_si_tiene_permiso():
    user = UserFactory()
    _con_permiso_cxc(user)
    asegurar_permisos_usuario_integracion(user, OPERACION_RECIBOS_CAJA_CREAR)
