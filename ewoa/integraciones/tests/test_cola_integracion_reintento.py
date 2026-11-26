"""Publicación Redis en reintentos."""

from __future__ import annotations

from unittest.mock import patch

from ewoa.integraciones.constants import EVENT_PROCESAR_MENSAJE
from ewoa.integraciones.services.cola_integracion import (
    publicar_procesar_mensaje_reintento,
)


@patch(
    "ewoa.integraciones.services.cola_integracion.EventOutboxService"
    ".registrar_y_publicar_on_commit"
)
def test_reintento_usa_correlation_distinto_al_mensaje_id(mock_registrar):
    publicar_procesar_mensaje_reintento(
        tenant_id=317,
        mensaje_id="6410318c-dc4d-485d-b945-6e62e2e7b2b4",
    )
    mock_registrar.assert_called_once()
    envelope = mock_registrar.call_args[0][1]
    assert envelope.event_type == EVENT_PROCESAR_MENSAJE
    assert envelope.correlation_id.startswith(
        "6410318c-dc4d-485d-b945-6e62e2e7b2b4:retry:"
    )
    assert envelope.correlation_id != "6410318c-dc4d-485d-b945-6e62e2e7b2b4"
