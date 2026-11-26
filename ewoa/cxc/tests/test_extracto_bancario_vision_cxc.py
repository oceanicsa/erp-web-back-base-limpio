"""Tests del servicio Vision extracto bancario (mock OpenRouter)."""

import sys
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

from ewoa.cxc.services.extracto_bancario_vision_service import (
    ExtractoBancarioVisionService,
)


def _mock_openai_module():
    mod = ModuleType("openai")
    mod.OpenAI = MagicMock()
    return mod


class TestExtractoBancarioVisionService:
    def test_esta_configurado_sin_key(self, settings):
        settings.OPENAI_API_KEY = ""
        assert ExtractoBancarioVisionService.esta_configurado() is False

    def test_esta_configurado_con_key(self, settings):
        settings.OPENAI_API_KEY = "sk-test"
        assert ExtractoBancarioVisionService.esta_configurado() is True

    def test_extraer_creditos_sin_imagenes(self):
        assert ExtractoBancarioVisionService.extraer_creditos(imagenes_base64=[]) == []

    def test_extraer_creditos_parsea_json(self, settings):
        settings.OPENAI_API_KEY = "sk-test"
        settings.OPENAI_BASE_URL = "https://openrouter.ai/api/v1"
        settings.OPENAI_VISION_MODEL = "openai/gpt-4o-mini"

        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='{"movimientos": [{"fecha": "2026-04-10", "valor": 1000, "descripcion": "Abono"}]}'
                )
            )
        ]
        mock_client.chat.completions.create.return_value = mock_response

        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value = mock_client

        with patch.dict(sys.modules, {"openai": mock_openai}):
            out = ExtractoBancarioVisionService.extraer_creditos(
                imagenes_base64=["abc123"],
                texto_crudo="texto pdf",
            )
        assert len(out) == 1
        assert out[0]["valor"] == 1000

    def test_extraer_creditos_json_invalido_retorna_vacio(self, settings):
        settings.OPENAI_API_KEY = "sk-test"
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="no-json"))]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value = mock_client

        with patch.dict(sys.modules, {"openai": mock_openai}):
            out = ExtractoBancarioVisionService.extraer_creditos(
                imagenes_base64=["abc"]
            )
        assert out == []

    def test_extraer_creditos_movimientos_no_lista(self, settings):
        settings.OPENAI_API_KEY = "sk-test"
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(message=MagicMock(content='{"movimientos": "invalid"}'))
        ]
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value = mock_client

        with patch.dict(sys.modules, {"openai": mock_openai}):
            out = ExtractoBancarioVisionService.extraer_creditos(
                imagenes_base64=["abc"]
            )
        assert out == []
