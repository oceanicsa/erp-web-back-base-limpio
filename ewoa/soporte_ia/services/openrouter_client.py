"""Llamadas OpenRouter para soporte IA."""

from __future__ import annotations

import json
import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)

_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def completar_json(
    cfg: dict[str, Any],
    *,
    system_prompt: str,
    user_prompt: str,
) -> tuple[dict[str, Any], dict[str, int]]:
    api_key = str(cfg.get("openrouter_api_key") or "").strip()
    if not api_key:
        raise ValueError("OpenRouter API key no configurada.")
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
    usage = payload.get("usage") or {}
    tokens = {
        "entrada": int(usage.get("prompt_tokens") or 0),
        "salida": int(usage.get("completion_tokens") or 0),
    }
    contenido = (
        (payload.get("choices") or [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    try:
        parsed = json.loads(contenido)
    except json.JSONDecodeError as exc:
        logger.warning("JSON inválido del LLM: %s", contenido[:200])
        raise ValueError("Respuesta del modelo no es JSON válido.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Respuesta del modelo debe ser un objeto JSON.")
    return parsed, tokens
