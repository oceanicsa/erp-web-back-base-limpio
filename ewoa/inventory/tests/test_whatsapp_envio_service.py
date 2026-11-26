"""Tests unitarios envío WhatsApp (normalización teléfono y cupo)."""

from unittest.mock import patch

import pytest

from ewoa.inventory.services.whatsapp_cupo_service import (
    CupoWhatsapp,
    _cupo_desde_admin_payload,
    obtener_cupo_whatsapp,
)
from ewoa.inventory.services.whatsapp_envio_service import (
    WhatsappEnvioService,
    _normalizar_telefono,
)
from ewoa.inventory.services.whatsapp_microservice_client import respuesta_es_exitosa


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("3001234567", "+573001234567"),
        ("573001234567", "+573001234567"),
        ("+57 300 123 4567", "+573001234567"),
        ("", None),
        ("123", None),
    ],
)
def test_normalizar_telefono(raw, expected):
    assert _normalizar_telefono(raw) == expected


def test_nombre_archivo_whatsapp_sanea_prefijo_punto_y_acentos():
    class _Tipo:
        descripcion = "Factura de Venta Electrónica"

    class _Doc:
        id = 458
        tipo_de_documento = _Tipo()
        prefijo = "."
        numero_documento = 181

    nombre = WhatsappEnvioService._nombre_archivo_whatsapp(_Doc())
    assert nombre == "Factura de Venta Electronica 181.pdf"


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"exito": True}, True),
        ({"success": True}, True),
        ({"exito": False}, False),
        ({"ok": True}, True),
        ({}, False),
    ],
)
def test_respuesta_es_exitosa(data, expected):
    assert respuesta_es_exitosa(data) is expected


def test_cupo_desde_admin_payload():
    cupo = _cupo_desde_admin_payload(
        {
            "whatsapp_envios_activo": True,
            "whatsapp_limite_envios_mensual": 100,
            "consumo_periodo": 40,
            "disponibles": 60,
            "puede_enviar": True,
        }
    )
    assert cupo.limite == 100
    assert cupo.consumo == 40
    assert cupo.puede_enviar is True


def test_cupo_desde_admin_payload_empresa_bloqueada():
    cupo = _cupo_desde_admin_payload(
        {
            "whatsapp_envios_activo": False,
            "whatsapp_limite_envios_mensual": 100000,
            "consumo_periodo": 0,
            "disponibles": 100000,
            "puede_enviar": False,
        }
    )
    assert cupo.activo is False
    assert cupo.puede_enviar is False


@pytest.mark.django_db
@patch("ewoa.inventory.services.whatsapp_cupo_service.get_empresa_whatsapp_cupo")
@patch("ewoa.inventory.services.whatsapp_cupo_service._leer_desde_admin_db")
def test_obtener_cupo_sin_admin(mock_admin_db, mock_admin):
    mock_admin_db.return_value = None
    mock_admin.return_value = None
    cupo = obtener_cupo_whatsapp(empresa_id=15, using_db="default")
    assert cupo.activo is False
    assert cupo.puede_enviar is False
    assert cupo.consumo_fuente == "admin_no_disponible"


@patch("ewoa.inventory.services.whatsapp_cupo_service.get_empresa_whatsapp_cupo")
def test_obtener_cupo_desde_admin(mock_admin):
    mock_admin.return_value = {
        "whatsapp_envios_activo": True,
        "whatsapp_limite_envios_mensual": 5,
        "consumo_periodo": 5,
        "disponibles": 0,
        "puede_enviar": False,
        "consumo_fuente": "tenant_db",
    }
    cupo = obtener_cupo_whatsapp(empresa_id=1, using_db="default")
    assert cupo.puede_enviar is False
    assert cupo.consumo == 5
