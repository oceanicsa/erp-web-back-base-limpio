"""
Llamadas a OpenRouter para contabilización IA (config desde admin).
"""

from __future__ import annotations

import json
import logging
from typing import Any

import requests

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadIaConfigAdminError,
)
from ewoa.contabilidad.services.contabilidad_ia_cupo_service import (
    ContabilidadIaCupoService,
)

logger = logging.getLogger(__name__)

_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class ContabilidadIaOpenRouterClient:
    @classmethod
    def _config(cls) -> dict[str, Any]:
        data = ContabilidadIaCupoService.config_admin()
        if not data or not str(data.get("openrouter_api_key") or "").strip():
            raise ContabilidadIaConfigAdminError()
        return data

    @classmethod
    def completar_json(  # pylint: disable=too-many-locals
        cls,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[dict[str, Any], dict[str, int]]:
        cfg = cls._config()
        api_key = str(cfg["openrouter_api_key"]).strip()
        modelo = str(cfg.get("modelo") or "openai/gpt-4o-mini")
        timeout = int(cfg.get("timeout_segundos") or 60)
        temperatura = float(cfg.get("temperatura") or 0)

        body = {
            "model": modelo,
            "temperature": temperatura,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        response = requests.post(
            _OPENROUTER_URL,
            headers=headers,
            json=body,
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        contenido = (
            payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        )
        usage = payload.get("usage") or {}
        tokens = {
            "entrada": int(usage.get("prompt_tokens") or 0),
            "salida": int(usage.get("completion_tokens") or 0),
        }
        try:
            parsed = json.loads(contenido)
        except json.JSONDecodeError:
            logger.warning("OpenRouter devolvió JSON inválido en contabilidad IA")
            raise ContabilidadIaConfigAdminError() from None
        if not isinstance(parsed, dict):
            raise ContabilidadIaConfigAdminError()
        parsed["_meta_modelo"] = modelo
        parsed["_meta_prompt_version"] = (cfg.get("prompt") or {}).get("version")
        return parsed, tokens
