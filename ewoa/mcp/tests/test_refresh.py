import datetime as dt

import pytest
from django.utils import timezone

from ewoa.mcp.models import McpClient, McpConexion, McpRefreshToken
from ewoa.mcp.oauth.refresh import (
    RefreshInvalido,
    canjear_refresh_token,
    emitir_refresh_token,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def conexion():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="cliente-refresh",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )
    return McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )


def test_emitir_devuelve_el_token_en_claro_y_guarda_solo_el_hash(conexion):
    en_claro = emitir_refresh_token(conexion)

    guardado = McpRefreshToken.objects.get()
    assert guardado.token_hash != en_claro
    assert len(guardado.token_hash) == 64


def test_canjear_devuelve_la_conexion_y_rota_el_token(conexion):
    original = emitir_refresh_token(conexion)

    conexion_devuelta, nuevo = canjear_refresh_token(original)

    assert conexion_devuelta.id == conexion.id
    assert nuevo != original
    assert McpRefreshToken.objects.count() == 2


def test_el_token_original_queda_marcado_como_consumido(conexion):
    original = emitir_refresh_token(conexion)

    canjear_refresh_token(original)

    consumido = McpRefreshToken.objects.order_by("creado_en").first()
    assert consumido.fue_consumido is True
    assert consumido.reemplazado_por is not None


def test_reusar_un_token_ya_canjeado_revoca_la_conexion(conexion):
    original = emitir_refresh_token(conexion)
    canjear_refresh_token(original)

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(original)

    conexion.refresh_from_db()
    assert conexion.esta_activa is False


def test_token_vencido_es_rechazado(conexion):
    en_claro = emitir_refresh_token(conexion)
    McpRefreshToken.objects.update(expira_en=timezone.now() - dt.timedelta(seconds=1))

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(en_claro)


def test_token_de_conexion_revocada_es_rechazado(conexion):
    en_claro = emitir_refresh_token(conexion)
    conexion.revocada_en = timezone.now()
    conexion.save(update_fields=["revocada_en"])

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(en_claro)


def test_refresh_con_client_id_ajeno_no_rota_el_token(conexion):
    original = emitir_refresh_token(conexion)
    otro_cliente = McpClient.objects.create(
        client_id="otro-cliente",
        nombre="Otro",
        redirect_uris="https://example.com/callback",
        application_type="web",
    )

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(original, client_id=otro_cliente.client_id)

    assert McpRefreshToken.objects.count() == 1
    conexion.refresh_from_db()
    assert conexion.esta_activa is True


def test_token_inexistente_es_rechazado():
    with pytest.raises(RefreshInvalido):
        canjear_refresh_token("token-que-nunca-existio")
