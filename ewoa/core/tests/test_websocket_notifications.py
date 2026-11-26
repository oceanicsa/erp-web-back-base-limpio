"""
Pruebas del stack WebSocket (Django Channels + NotificationConsumer + notification_service).

Para **carga / rendimiento** (muchas conexiones y broadcasts), usar el comando de gestión
``python manage.py ws_notificaciones_carga`` (véase ``ewoa/core/management/commands/ws_notificaciones_carga.py``).

Recomendación para una suite "máxima" en CI:
- Forzar capa en memoria: ``CHANNEL_LAYER_BACKEND=memory`` o ``ERP_LOGIN_LOCAL_SPEEDUPS=1``
  (ver ``config/settings/test.py``).
- Opcional: segunda job con ``CHANNEL_LAYER_BACKEND=redis`` y Redis levantado, para
  validar el mismo comportamiento contra ``channels_redis``.

Casos cubiertos aquí:
1. API interna ``POST /api/internal/notificar-resultado-pago/`` (token + cuerpo).
2. ``enviar_notificacion_empresa`` / ``enviar_resultado_pago_empresa`` empujan al grupo
   y el cliente WS recibe JSON esperado (vía ``WebsocketCommunicator``).
3. Conexión rechazada sin usuario o sin empresa.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch
from uuid import uuid4

import pytest
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import override_settings
from rest_framework.test import APIClient

from ewoa.core.consumers import NotificationConsumer
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.services import notification_service as ns
from ewoa.core.services.notification_service import enviar_resultado_pago_empresa
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.core.views import internal_views
from ewoa.users.tests.factories import UserFactory


def _run_async(coro):
    """Ejecuta corutina sin depender de pytest-asyncio."""
    return asyncio.get_event_loop_policy().get_event_loop().run_until_complete(coro)


@pytest.fixture
def configuracion_bd_suscriptores(db):
    """Suscriptor.save() exige host y puerto en configuración general."""
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": "host.docker.internal"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": "5437"},
    )


@pytest.fixture
def empresa_y_usuario(db, configuracion_bd_suscriptores):
    from ewoa.core.tests.factories import SuscriptorFactory

    uid = uuid4().hex[:12]
    empresa = SuscriptorEmpresaFactory(
        suscriptor=SuscriptorFactory(
            identificacion=f"WS{uid}",
            email=f"ws_{uid}@test.com",
        ),
        nit=uid.upper()[:12],
    )
    user = UserFactory(empresa=empresa)
    return empresa, user


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-service-token-ws")
def test_internal_notificar_resultado_pago_rechaza_sin_token():
    client = APIClient()
    r = client.post(
        "/api/internal/notificar-resultado-pago/",
        {
            "empresa_id": 1,
            "transaccion_id": 99,
            "estado": "PAGADA",
        },
        format="json",
    )
    assert r.status_code == 403


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-service-token-ws")
def test_internal_notificar_resultado_pago_validacion():
    client = APIClient()
    r = client.post(
        "/api/internal/notificar-resultado-pago/",
        {},
        format="json",
        HTTP_X_ERP_SERVICE_TOKEN="test-service-token-ws",
    )
    assert r.status_code == 400


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN="test-service-token-ws")
def test_internal_notificar_resultado_pago_ok_llama_enviar(empresa_y_usuario):
    empresa, _user = empresa_y_usuario
    client = APIClient()
    with patch.object(
        internal_views,
        "enviar_resultado_pago_empresa",
        wraps=enviar_resultado_pago_empresa,
    ) as spy:
        r = client.post(
            "/api/internal/notificar-resultado-pago/",
            {
                "empresa_id": empresa.id,
                "transaccion_id": 42,
                "estado": "PAGADA",
                "titulo": "Pago",
                "mensaje": "OK",
            },
            format="json",
            HTTP_X_ERP_SERVICE_TOKEN="test-service-token-ws",
        )
    assert r.status_code == 200
    spy.assert_called_once_with(
        empresa_id=empresa.id,
        transaccion_id=42,
        estado="PAGADA",
        titulo="Pago",
        mensaje="OK",
    )


@pytest.mark.django_db
def test_ws_rechaza_usuario_anonimo():
    async def _():
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        communicator.scope["user"] = AnonymousUser()
        connected, _ = await communicator.connect()
        assert connected is False

    _run_async(_())


@pytest.mark.django_db
def test_ws_rechaza_usuario_sin_empresa():
    user = UserFactory(empresa=None)

    async def _():
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        communicator.scope["user"] = user
        connected, _ = await communicator.connect()
        assert connected is False

    _run_async(_())


@pytest.mark.django_db
def test_ws_conecta_y_recibe_notificacion(empresa_y_usuario):
    empresa, user = empresa_y_usuario

    async def _():
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        communicator.scope["user"] = user
        connected, _ = await communicator.connect()
        assert connected is True

        channel_layer = get_channel_layer()
        assert channel_layer is not None
        await channel_layer.group_send(
            f"empresa_{empresa.id}",
            {
                "type": "notificacion",
                "titulo": "Prueba",
                "mensaje": "Hola WS",
                "nivel": "success",
            },
        )
        raw = await communicator.receive_from()
        data = json.loads(raw)
        assert data["type"] == "NOTIFICACION"
        assert data["titulo"] == "Prueba"
        assert data["mensaje"] == "Hola WS"
        assert data["nivel"] == "success"
        await communicator.disconnect()

    _run_async(_())


@pytest.mark.django_db
def test_ws_recibe_resultado_pago(empresa_y_usuario):
    empresa, user = empresa_y_usuario

    async def _():
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        communicator.scope["user"] = user
        await communicator.connect()

        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"empresa_{empresa.id}",
            {
                "type": "resultado_pago",
                "transaccion_id": 7,
                "estado": "PAGADA",
                "titulo": "Pago",
                "mensaje": "Listo",
            },
        )
        data = json.loads(await communicator.receive_from())
        assert data["type"] == "RESULTADO_PAGO"
        assert data["transaccion_id"] == 7
        assert data["estado"] == "PAGADA"
        await communicator.disconnect()

    _run_async(_())


@pytest.mark.django_db
def test_enviar_notificacion_empresa_servicio_integracion(empresa_y_usuario):
    """Misma ruta que usa el negocio: async_to_sync + group_send interno."""
    empresa, user = empresa_y_usuario

    async def _():
        communicator = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        communicator.scope["user"] = user
        await communicator.connect()

        # async_to_sync dentro del servicio no puede ejecutarse en el mismo hilo que el
        # loop del WebsocketCommunicator; el servicio real se invoca desde un worker.
        await asyncio.to_thread(
            ns.enviar_notificacion_empresa,
            empresa.id,
            "Título svc",
            "Mensaje svc",
            "warning",
        )
        data = json.loads(await communicator.receive_from())
        assert data["type"] == "NOTIFICACION"
        assert data["nivel"] == "warning"
        await communicator.disconnect()

    _run_async(_())
