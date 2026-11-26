"""
Worker: permiso ERP rechaza sin reintento.
"""

# pylint: disable=protected-access

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.models.mensaje import (
    EstadoIntegracionMensaje,
    IntegracionMensaje,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.mensaje_procesador_service import (
    IntegracionMensajeProcesadorService,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_procesador_rechaza_permiso_usuario_sin_reintento():
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="Recibos",
        scopes="recibos_caja.crear mensajes.leer",
    )
    cliente = creado["cliente"]
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    cliente.usuario_integracion_id = user.id
    cliente.save(update_fields=["usuario_integracion_id"])

    mensaje = IntegracionMensaje.objects.create(
        cliente_id=cliente.client_id,
        operacion="recibos_caja.crear",
        estado=EstadoIntegracionMensaje.PENDIENTE,
        llave_idempotencia=str(uuid.uuid4()),
        payload={
            "recibos_caja": [
                {
                    "tipo_documento": "recibo",
                    "fecha": "2026-04-10",
                    "tercero": 1,
                    "bodega": 1,
                    "valor_cuenta_bancaria": [
                        {"cuenta_bancaria_caja": 1, "valor_recibido": "1"}
                    ],
                }
            ]
        },
        proximo_intento=timezone.now(),
    )

    def _alias(_eid):
        return "default"

    with patch(
        "ewoa.integraciones.services.mensaje_procesador_service.alias_bd_empresa",
        side_effect=_alias,
    ), patch(
        "ewoa.integraciones.services.integracion_entrada_recibo_service."
        "alias_bd_empresa",
        side_effect=_alias,
    ):
        IntegracionMensajeProcesadorService._procesar_uno(
            mensaje,
            tenant_id=empresa.id,
            db_alias="default",
        )

    mensaje.refresh_from_db()
    assert mensaje.estado == EstadoIntegracionMensaje.RECHAZADO
    assert mensaje.error_codigo == "INTEGRACION_PERMISO_USUARIO"
    assert "cxc.add_recibocaja" in mensaje.error_detalle
