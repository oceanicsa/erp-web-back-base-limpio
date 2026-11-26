"""Consulta de eventos Faclatam no debe mutar estado_envio DIAN del documento."""

import pytest

from ewoa.inventory.views.faclatam import (
    _endpoint_debe_actualizar_estado_envio_documento,
    _es_endpoint_consulta_eventos,
    _es_endpoint_envio_evento,
    _mensaje_consulta_eventos_sin_eventos,
)


@pytest.mark.unit
def test_consulta_eventos_no_actualiza_estado_envio():
    assert _es_endpoint_consulta_eventos("status/events-document/ABC")
    assert not _endpoint_debe_actualizar_estado_envio_documento(
        "status/events-document/ABC"
    )


@pytest.mark.unit
def test_envio_evento_no_actualiza_estado_envio():
    assert _es_endpoint_envio_evento("send-event")
    assert not _endpoint_debe_actualizar_estado_envio_documento("send-event-data")


@pytest.mark.unit
def test_invoice_si_actualiza_estado_envio():
    assert _endpoint_debe_actualizar_estado_envio_documento("invoice")
    assert _endpoint_debe_actualizar_estado_envio_documento("credit-note")


@pytest.mark.unit
def test_mensaje_sin_eventos_detectado():
    assert _mensaje_consulta_eventos_sin_eventos(
        "Sin eventos!",
        {"success": False, "message": "Sin eventos!"},
    )
    assert _mensaje_consulta_eventos_sin_eventos(
        "",
        {
            "message": (
                "EL CUFE o Factura consultada no tiene a la fecha eventos asociados."
            )
        },
    )
    assert not _mensaje_consulta_eventos_sin_eventos(
        "Certificado vencido",
        {"success": False, "message": "Certificado vencido"},
    )
