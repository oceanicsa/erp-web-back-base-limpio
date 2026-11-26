"""Extracción de datos de factura usando OpenAI Vision API (gpt-4o-mini)."""

from __future__ import annotations
from django.utils.translation import gettext as _

import json
import logging
from typing import Any, Dict, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

_MODEL = "gpt-4o-mini"
_MAX_TOKENS = 2048
_openai_client = None

_SYSTEM_PROMPT = """\
Eres un asistente especializado en extraer información de facturas de compra colombianas
(facturas electrónicas FE y documentos equivalentes).
Tu tarea es leer la factura proporcionada y devolver ÚNICAMENTE un objeto JSON con la estructura indicada.
No incluyas texto adicional, solo el JSON.

Reglas generales:
- Si un campo no se puede determinar con certeza, usa null.
- Las fechas deben tener formato YYYY-MM-DD.
- Los valores numéricos deben ser números JSON (no strings).
- Extrae TODOS los ítems de la tabla de productos/servicios.
- Para impuesto_porcentaje usa el porcentaje entero (ej. 19 para IVA 19%).

Reglas Colombia / factura de COMPRA (muy importante):
- El PROVEEDOR es quien EMITE la factura (razón social y NIT en el encabezado superior del documento).
- proveedor_nit: solo el número base del NIT, SIN dígito de verificación (sin guión ni dígito después del guión). Ej.: "901534525-5" → "901534525".
- proveedor_telefono y proveedor_correo: teléfono y correo del emisor/proveedor si aparecen en la factura; null si no están visibles.
- NO uses el bloque "Señores", "Cliente" ni "Adquirente" como proveedor: ese es el comprador.
- numero_factura: número junto a "Factura electrónica de venta No." o equivalente (ej. "FE 65004").
- fecha: prioriza "Generación" o "Expedición"; si solo hay una fecha visible, usa esa.
- subtotal: "Total Bruto" o base gravable antes de IVA.
- impuestos: total del IVA (ej. fila "IVA 19%").
- total: "Total a Pagar" (NO uses Total Bruto como total).
- valor_unitario: columna "Vr. Unitario" / valor unitario SIN IVA incluido.
- cantidad: columna Cantidad.
- observacion: texto del campo Observaciones si existe.

Formato numérico colombiano:
- Convierte 198.355,00 → 198355.00
- Convierte 166.684,87 → 166684.87
- Elimina separadores de miles antes de devolver el número.
"""

_USER_PROMPT_BASE = """\
Extrae los datos de la siguiente factura de compra y retorna SOLO este JSON:

{
  "proveedor_nombre": string | null,
  "proveedor_nit": string | null,
  "proveedor_telefono": string | null,
  "proveedor_correo": string | null,
  "numero_factura": string | null,
  "fecha": "YYYY-MM-DD" | null,
  "subtotal": number | null,
  "impuestos": number | null,
  "total": number | null,
  "observacion": string | null,
  "items": [
    {
      "descripcion": string,
      "codigo_proveedor": string | null,
      "cantidad": number,
      "valor_unitario": number,
      "impuesto_porcentaje": number | null
    }
  ]
}
"""


class FacturaOcrVisionService:
    """Llama a la OpenAI Vision API para extraer datos estructurados de una factura."""

    @staticmethod
    def _get_openai_client():
        global _openai_client  # noqa: PLW0603
        if _openai_client is not None:
            return _openai_client

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "openai no está instalado. Agréguelo a requirements/base.txt."
            ) from exc

        api_key = (getattr(settings, "OPENAI_API_KEY", None) or "").strip()
        if not api_key:
            raise RuntimeError(_("OPENAI_API_KEY no está configurado en settings."))

        base_url = getattr(settings, "OPENAI_BASE_URL", None) or None
        client_kwargs: Dict[str, Any] = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url

        _openai_client = OpenAI(**client_kwargs)
        return _openai_client

    @staticmethod
    def extraer_datos_factura(
        imagen_base64: str,
        mime: str,
        texto_crudo: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Envía imagen (+ texto crudo opcional) a gpt-4o-mini y retorna dict con datos de factura.

        Args:
            imagen_base64: Imagen en base64.
            mime: MIME type de la imagen ("image/png", "image/jpeg", etc.).
            texto_crudo: Texto extraído directamente del PDF (pre-extracción). Puede ser None.

        Returns:
            Dict con campos: proveedor_nombre, proveedor_nit, numero_factura, fecha,
            subtotal, impuestos, total, observacion, items[].
        """
        model = (getattr(settings, "OPENAI_VISION_MODEL", None) or _MODEL).strip()
        client = FacturaOcrVisionService._get_openai_client()

        user_content: list[Dict[str, Any]] = []

        texto_usuario = _USER_PROMPT_BASE
        if texto_crudo:
            texto_usuario = (
                f"{_USER_PROMPT_BASE}\n\n"
                f"Texto extraído automáticamente del PDF (puede tener errores de layout):\n"
                f"```\n{texto_crudo[:3000]}\n```\n\n"
                f"Verifica y corrige usando la imagen adjunta."
            )

        user_content.append({"type": "text", "text": texto_usuario})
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
                "OCR Vision: respuesta no es JSON válido. Respuesta: %s",
                contenido[:500],
            )
            datos = {}

        return datos
