"""Tokens de confirmación MCP Oceanic."""

import pytest

from ewoa.mcp.protocol.errores import ErrorMcp
from ewoa.mcp_oceanic.services.confirmacion_service import (
    consumir_token_confirmacion,
    emitir_token_confirmacion,
)

pytestmark = pytest.mark.django_db


def test_token_confirmacion_un_solo_uso():
    token = emitir_token_confirmacion(
        usuario_id=1,
        tool="crear_tercero",
        payload={"payload": {"descripcion": "Acme"}},
    )
    datos = consumir_token_confirmacion(
        usuario_id=1, tool="crear_tercero", token=token
    )
    assert datos["payload"]["descripcion"] == "Acme"
    with pytest.raises(ErrorMcp):
        consumir_token_confirmacion(
            usuario_id=1, tool="crear_tercero", token=token
        )
