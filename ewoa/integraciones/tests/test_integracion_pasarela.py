"""
Tests tubo pasarela integraciones.
"""

# pylint: disable=protected-access

from __future__ import annotations

import json
import time
import uuid
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.constants import SCOPE_DOCUMENTOS_CREAR, SCOPE_MENSAJES_LEER
from ewoa.integraciones.models.mensaje import (
    EstadoIntegracionMensaje,
    IntegracionMensaje,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.mensaje_procesador_service import (
    IntegracionMensajeProcesadorService,
)
from ewoa.integraciones.services.secret_util import material_firma_request
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

pytestmark = pytest.mark.django_db


def test_ingesta_documentos_idempotencia(api_client, mocker):
    mocker.patch(
        "ewoa.integraciones.services.mensaje_ingesta_service.publicar_procesar_mensaje",
    )
    mocker.patch(
        "ewoa.integraciones.services.autenticacion_service."
        "get_plan_suscripcion_from_admin",
        return_value={},
    )
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Test",
        scopes=f"{SCOPE_DOCUMENTOS_CREAR} {SCOPE_MENSAJES_LEER}",
    )
    secret = creado["client_secret"]
    client_id = creado["cliente"].client_id
    body = [
        {
            "tipo_documento": "fv",
            "prefijo": "FV",
            "numero": 1,
            "fecha": "2025-01-01",
            "documento_items": [
                {
                    "producto_codigo": "PLACEHOLDER",
                    "cantidad": 1,
                    "precio_unitario": 1,
                }
            ],
        }
    ]
    raw = json.dumps(body).encode("utf-8")
    ts = str(int(time.time()))
    ruta = "/api/integraciones/documentos/"
    firma = generar_firma_oc(material_firma_request(ts, raw, ruta), secret)
    url = ruta
    headers = {
        "HTTP_X_CLIENT_ID": client_id,
        "HTTP_X_TIMESTAMP": ts,
        "HTTP_X_FIRMA": firma,
        "HTTP_X_IDEMPOTENCY_KEY": "clave-1",
    }
    r1 = api_client.post(url, data=raw, content_type="application/json", **headers)
    assert r1.status_code == 202, r1.content
    r2 = api_client.post(url, data=raw, content_type="application/json", **headers)
    assert r2.status_code == 200
    assert r1.json()["mensaje_id"] == r2.json()["mensaje_id"]


def test_worker_rechaza_handler_pendiente():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Worker",
        scopes=SCOPE_DOCUMENTOS_CREAR,
    )
    bind_tenant_context_for_empresa(empresa)

    def _alias(_empresa_id: int) -> str:
        bind_tenant_context_for_empresa(empresa)
        return "default"

    mensaje = IntegracionMensaje.objects.create(
        cliente_id=creado["cliente"].client_id,
        operacion="documentos.crear",
        llave_idempotencia=str(uuid.uuid4()),
        payload={
            "documentos": [
                {
                    "tipo_documento": "fv",
                    "numero": 9,
                    "fecha": "2025-01-01",
                    "prefijo": "FV",
                    "documento_items": [
                        {
                            "producto_codigo": "NOEXISTE",
                            "cantidad": 1,
                            "precio_unitario": 100,
                            "porcentaje_iva": 19,
                        }
                    ],
                }
            ]
        },
        proximo_intento=timezone.now(),
    )
    with patch(
        "ewoa.integraciones.services.mensaje_procesador_service.alias_bd_empresa",
        side_effect=_alias,
    ), patch(
        "ewoa.integraciones.services.sistext_documento_service.alias_bd_empresa",
        side_effect=_alias,
    ):
        IntegracionMensajeProcesadorService._procesar_uno(
            mensaje,
            tenant_id=empresa.id,
        )
    mensaje.refresh_from_db()
    assert mensaje.estado == EstadoIntegracionMensaje.RECHAZADO
