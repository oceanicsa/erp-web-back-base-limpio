"""Extracción de créditos de extracto bancario vía OpenRouter / Vision (mismo stack que FC compra)."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

_MODEL = "gpt-4o-mini"
_MAX_TOKENS = 4096

_SYSTEM_PROMPT = """\
Eres un asistente especializado en leer extractos bancarios colombianos.
Tu tarea es identificar ÚNICAMENTE las ENTRADAS de dinero (créditos, abonos, consignaciones recibidas).
NO incluyas débitos, retiros, comisiones ni cargos.

Devuelve SOLO un objeto JSON con la estructura indicada, sin texto adicional.

Reglas:
- fecha: formato YYYY-MM-DD.
- valor: número positivo en pesos colombianos (sin símbolo $).
- Convierte formato colombiano 1.234.567,89 → 1234567.89.
- descripcion: texto del movimiento tal como aparece (referencia, concepto).
- Si no hay créditos legibles, retorna movimientos: [].
"""

_USER_PROMPT = """\
Analiza el extracto bancario (imagen y/o texto adjunto) y retorna SOLO este JSON:

{
  "movimientos": [
    {
      "fecha": "YYYY-MM-DD",
      "valor": number,
      "descripcion": string
    }
  ]
}

Incluye únicamente créditos / entradas de dinero.
"""


class ExtractoBancarioVisionService:
    """
    Usa la misma configuración OpenRouter que factura compra:
    OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_VISION_MODEL.
    """

    @staticmethod
    def esta_configurado() -> bool:
        return bool((getattr(settings, "OPENAI_API_KEY", None) or "").strip())

    @classmethod
    def extraer_creditos(
        cls,
        *,
        imagenes_base64: List[str],
        mime: str = "image/png",
        texto_crudo: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Envía una o más páginas del extracto a Vision y retorna lista de créditos crudos.
        """
        if not imagenes_base64:
            return []

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "openai no está instalado. Agréguelo a requirements/base.txt."
            ) from exc

        api_key = (getattr(settings, "OPENAI_API_KEY", None) or "").strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY no está configurado en settings.")

        base_url = getattr(settings, "OPENAI_BASE_URL", None) or None
        model = (getattr(settings, "OPENAI_VISION_MODEL", None) or _MODEL).strip()

        client_kwargs: Dict[str, Any] = {"api_key": api_key, "timeout": 60.0}
        if base_url:
            client_kwargs["base_url"] = base_url
        client = OpenAI(**client_kwargs)

        user_content: List[Dict[str, Any]] = []
        texto_usuario = _USER_PROMPT
        if texto_crudo:
            texto_usuario = (
                f"{_USER_PROMPT}\n\n"
                f"Texto extraído del PDF (puede tener errores de layout):\n"
                f"```\n{texto_crudo[:8000]}\n```\n\n"
                f"Verifica y completa usando las imágenes adjuntas."
            )
        user_content.append({"type": "text", "text": texto_usuario})

        for imagen_base64 in imagenes_base64[:5]:
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{mime};base64,{imagen_base64}",
                        "detail": "high",
                    },
                }
            )

        response = client.chat.completions.create(
            model=model,
            max_tokens=_MAX_TOKENS,
            temperature=0,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            response_format={"type": "json_object"},
        )

        contenido = response.choices[0].message.content or "{}"
        try:
            datos = json.loads(contenido)
        except json.JSONDecodeError:
            logger.warning(
                "Extracto Vision: respuesta no es JSON válido. Respuesta: %s",
                contenido[:500],
            )
            return []

        movimientos = datos.get("movimientos")
        if not isinstance(movimientos, list):
            return []
        return [m for m in movimientos if isinstance(m, dict)]
