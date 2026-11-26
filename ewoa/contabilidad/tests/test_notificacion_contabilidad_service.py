"""Pruebas notificación pendiente contabilidad (dirigida al usuario del documento)."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import patch
from uuid import uuid4

import pytest
from channels.testing import WebsocketCommunicator

from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_INVENTORY
from ewoa.contabilidad.services.notificacion_contabilidad_service import (
    notificar_pendiente_contabilidad,
)
from ewoa.core.consumers import NotificationConsumer
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.services.notification_service import enviar_notificacion_usuario
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.users.tests.factories import UserFactory


def _run_async(coro):
    return asyncio.get_event_loop_policy().get_event_loop().run_until_complete(coro)


@pytest.fixture
def configuracion_bd_suscriptores(db):
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": "host.docker.internal"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": "5437"},
    )


@pytest.fixture
def empresa_y_usuarios(db, configuracion_bd_suscriptores):
    from ewoa.core.tests.factories import SuscriptorFactory

    uid = uuid4().hex[:12]
    empresa = SuscriptorEmpresaFactory(
        suscriptor=SuscriptorFactory(
            identificacion=f"CTB{uid}",
            email=f"ctb_{uid}@test.com",
        ),
        nit=uid.upper()[:12],
    )
    usuario_doc = UserFactory(empresa=empresa)
    otro_usuario = UserFactory(empresa=empresa)
    return empresa, usuario_doc, otro_usuario


@pytest.mark.django_db
def test_notificacion_usuario_solo_lo_recibe_el_destinatario(empresa_y_usuarios):
    _, usuario_doc, otro_usuario = empresa_y_usuarios

    async def _ws_flow():
        comm_dest = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        comm_dest.scope["user"] = usuario_doc
        comm_otro = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        comm_otro.scope["user"] = otro_usuario

        await comm_dest.connect()
        await comm_otro.connect()

        await asyncio.to_thread(
            enviar_notificacion_usuario,
            usuario_doc.id,
            "Pendiente de contabilidad",
            "CTBEVT_002 — prueba",
            "warning",
        )

        msg_dest = json.loads(await comm_dest.receive_from(timeout=2))
        with pytest.raises(asyncio.TimeoutError):
            await comm_otro.receive_from(timeout=0.3)

        await comm_dest.disconnect()
        try:
            await comm_otro.disconnect()
        except asyncio.CancelledError:
            pass
        return msg_dest

    data = _run_async(_ws_flow())
    assert data["type"] == "NOTIFICACION"
    assert data["nivel"] == "warning"
    assert "CTBEVT_002" in data["mensaje"]


@pytest.mark.django_db
def test_notificar_pendiente_contabilidad_usa_usuario_del_documento(empresa_y_usuarios):
    empresa, usuario_doc, _ = empresa_y_usuarios
    doc = DocumentoFactory(usuario=usuario_doc)

    with patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_usuario"
    ) as mock_usuario, patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_empresa"
    ) as mock_empresa:
        notificar_pendiente_contabilidad(
            empresa_id=empresa.id,
            origen=ORIGEN_INVENTORY,
            documento_id=doc.id,
            codigo_error="CTBEVT_030",
            mensaje_error="Sin cuenta proceso",
            db_alias=None,
        )

    mock_usuario.assert_called_once()
    assert mock_usuario.call_args.args[0] == usuario_doc.id
    assert "CTBEVT_030" in mock_usuario.call_args.args[1]
    assert "Sin cuenta proceso" in mock_usuario.call_args.args[2]
    mock_empresa.assert_called_once()
    assert mock_empresa.call_args.args[0] == empresa.id


@pytest.mark.django_db
def test_sin_usuario_en_documento_igual_notifica_empresa(empresa_y_usuarios):
    empresa, _, _ = empresa_y_usuarios
    doc = DocumentoFactory(usuario=None)

    with patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_usuario"
    ) as mock_usuario, patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_empresa"
    ) as mock_empresa:
        notificar_pendiente_contabilidad(
            empresa_id=empresa.id,
            origen=ORIGEN_INVENTORY,
            documento_id=doc.id,
            codigo_error="CTBEVT_002",
            mensaje_error="Error",
            db_alias=None,
        )

    mock_usuario.assert_not_called()
    mock_empresa.assert_called_once()
    assert mock_empresa.call_args.args[0] == empresa.id


@pytest.mark.django_db
def test_usuario_disparador_tiene_prioridad_sobre_usuario_documento(
    empresa_y_usuarios,
):
    empresa, usuario_doc, usuario_sesion = empresa_y_usuarios
    doc = DocumentoFactory(usuario=usuario_doc)

    with patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_usuario"
    ) as mock_usuario, patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_empresa"
    ):
        notificar_pendiente_contabilidad(
            empresa_id=empresa.id,
            origen=ORIGEN_INVENTORY,
            documento_id=doc.id,
            codigo_error="CTBEVT_030",
            mensaje_error="Sin cuenta proceso",
            db_alias=None,
            usuario_disparador_id=usuario_sesion.id,
        )

    mock_usuario.assert_called_once()
    assert mock_usuario.call_args.args[0] == usuario_sesion.id


@pytest.mark.django_db
def test_notificar_contabilizacion_exitosa_usa_usuario_del_documento(
    empresa_y_usuarios,
):
    empresa, usuario_doc, _ = empresa_y_usuarios
    doc = DocumentoFactory(usuario=usuario_doc)

    with patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_usuario"
    ) as mock_enviar:
        from ewoa.contabilidad.services.notificacion_contabilidad_service import (
            notificar_contabilizacion_exitosa,
        )

        notificar_contabilizacion_exitosa(
            empresa_id=empresa.id,
            origen=ORIGEN_INVENTORY,
            documento_id=doc.id,
            documento_ct_id=99,
            db_alias=None,
        )

    mock_enviar.assert_called_once()
    assert mock_enviar.call_args.args[0] == usuario_doc.id
    assert mock_enviar.call_args.args[1] == "Contabilización exitosa"
    assert "Comprobante contable #99" in mock_enviar.call_args.args[2]
    assert mock_enviar.call_args.kwargs["nivel"] == "success"


@pytest.mark.django_db
def test_notificar_fallo_encolado_contabilidad_usa_usuario_del_documento(
    empresa_y_usuarios,
):
    empresa, usuario_doc, _ = empresa_y_usuarios
    doc = DocumentoFactory(usuario=usuario_doc)

    with patch(
        "ewoa.contabilidad.services.notificacion_contabilidad_service."
        "enviar_notificacion_usuario"
    ) as mock_enviar:
        from ewoa.contabilidad.services.notificacion_contabilidad_service import (
            notificar_fallo_encolado_contabilidad,
        )

        notificar_fallo_encolado_contabilidad(
            empresa_id=empresa.id,
            origen=ORIGEN_INVENTORY,
            documento_id=doc.id,
            error="redis no disponible",
            evento_cola_id=42,
            db_alias=None,
        )

    mock_enviar.assert_called_once()
    assert mock_enviar.call_args.args[0] == usuario_doc.id
    assert mock_enviar.call_args.args[1] == "Contabilización no encolada"
    assert "redis no disponible" in mock_enviar.call_args.args[2]
    assert "Evento cola #42" in mock_enviar.call_args.args[2]
    assert mock_enviar.call_args.kwargs["nivel"] == "warning"
