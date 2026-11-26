"""Invariantes de los cuatro modelos de la app ``mcp``."""

import datetime as dt

import pytest
from django.utils import timezone

from ewoa.mcp.models import McpAuditEntry, McpClient, McpConexion, McpRefreshToken
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _crear_cliente(client_id: str = "abc123", nombre: str = "ChatGPT") -> McpClient:
    return McpClient.objects.create(
        client_id=client_id,
        nombre=nombre,
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )


def test_cliente_se_representa_por_su_nombre():
    cliente = _crear_cliente()

    assert str(cliente) == "ChatGPT"


def test_conexion_vincula_usuario_cliente_y_empresa():
    usuario = UserFactory()
    cliente = _crear_cliente(nombre="Claude")

    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )

    assert conexion.empresa_id == 42
    assert conexion.revocada_en is None


def test_conexion_expone_sus_scopes_como_conjunto():
    usuario = UserFactory()
    cliente = _crear_cliente(client_id="xyz", nombre="Gemini")

    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=1,
        scopes="erp:productos:read erp:terceros:read",
    )

    assert conexion.scopes_como_conjunto() == frozenset(
        {"erp:productos:read", "erp:terceros:read"}
    )


def test_refresh_token_nace_sin_consumir():
    usuario = UserFactory()
    cliente = _crear_cliente(client_id="refresh-1")
    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )

    refresh = McpRefreshToken.objects.create(
        conexion=conexion,
        token_hash="a" * 64,
        expira_en=timezone.now() + dt.timedelta(days=30),
    )

    assert refresh.fue_consumido is False
    assert refresh.reemplazado_por is None


def test_entrada_de_auditoria_guarda_la_metrica_de_la_llamada():
    entrada = McpAuditEntry.objects.create(
        usuario_id=1,
        empresa_id=42,
        client_id="abc123",
        tool="buscar_productos",
        argumentos={"texto": "coca"},
        filas_devueltas=3,
        duracion_ms=120,
        exitoso=True,
        jti="00000000-0000-0000-0000-000000000000",
    )

    assert entrada.exitoso is True
    assert entrada.filas_devueltas == 3
