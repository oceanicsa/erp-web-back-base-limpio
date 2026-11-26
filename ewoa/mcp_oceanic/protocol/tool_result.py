"""Ensambla CallToolResult MCP (texto + PDF embebido + enlace)."""

from __future__ import annotations

import copy
import json
from typing import Any

_LIMITE_TEXTO_DATOS = 14_000


def _buscar_entrega_pdf(obj: Any, profundidad: int = 0) -> dict[str, Any] | None:
    if profundidad > 6 or obj is None:
        return None
    if isinstance(obj, dict):
        entrega = obj.get("entrega_pdf")
        if isinstance(entrega, dict) and (
            entrega.get("pdf_base64") or entrega.get("url_descarga")
        ):
            return entrega
        for valor in obj.values():
            hallado = _buscar_entrega_pdf(valor, profundidad + 1)
            if hallado:
                return hallado
    return None


def _datos_para_modelo(datos: Any) -> Any:
    if datos is None:
        return {}
    clon = copy.deepcopy(datos)
    entrega = _buscar_entrega_pdf(clon)
    if entrega is not None:
        entrega.pop("pdf_base64", None)
    return clon


def _texto_desde_salida(resumen: str, datos: Any) -> str:
    texto = (resumen or "").strip()
    if datos is None:
        return texto
    try:
        cuerpo = json.dumps(
            _datos_para_modelo(datos),
            ensure_ascii=False,
            default=str,
            indent=2,
        )
    except (TypeError, ValueError):
        cuerpo = str(_datos_para_modelo(datos))
    if len(cuerpo) > _LIMITE_TEXTO_DATOS:
        cuerpo = cuerpo[:_LIMITE_TEXTO_DATOS] + "\n… (truncado)"
    if cuerpo:
        texto = f"{texto}\n\n{cuerpo}" if texto else cuerpo
    entrega = _buscar_entrega_pdf(datos)
    if entrega and entrega.get("url_descarga"):
        texto += f"\n\nPDF: {entrega['url_descarga']}"
    return texto


def _bloque_resource_pdf(entrega: dict[str, Any]) -> dict[str, Any] | None:
    blob = entrega.get("pdf_base64")
    if not blob:
        return None
    uri = entrega.get("url_descarga") or (
        f"erp://pdf/{entrega.get('sha256', 'documento')}"
    )
    bloque: dict[str, Any] = {
        "type": "resource",
        "resource": {
            "uri": uri,
            "mimeType": entrega.get("content_type") or "application/pdf",
            "blob": blob,
        },
        "annotations": {"audience": ["user", "assistant"]},
    }
    return bloque


def _bloque_enlace_pdf(entrega: dict[str, Any]) -> dict[str, Any] | None:
    url = entrega.get("url_descarga")
    if not url:
        return None
    return {
        "type": "resource_link",
        "uri": url,
        "name": entrega.get("filename") or "documento.pdf",
        "description": "PDF generado por el ERP (enlace temporal)",
        "mimeType": entrega.get("content_type") or "application/pdf",
        "annotations": {"audience": ["user"]},
    }


def construir_resultado_tool(salida: dict[str, Any]) -> dict[str, Any]:
    """
    CallToolResult: content multimodal, structuredContent sin binarios enormes.
    """
    resumen = salida.get("resumen") or ""
    datos = salida.get("datos")
    entrega = _buscar_entrega_pdf(datos) or salida.get("entrega_pdf")

    contenido: list[dict[str, Any]] = [
        {"type": "text", "text": _texto_desde_salida(resumen, datos)},
    ]
    if isinstance(entrega, dict):
        enlace = _bloque_enlace_pdf(entrega)
        if enlace:
            contenido.append(enlace)
        recurso = _bloque_resource_pdf(entrega)
        if recurso:
            contenido.append(recurso)

    resultado: dict[str, Any] = {
        "content": contenido,
        "structuredContent": _datos_para_modelo(datos) if datos is not None else {},
        "isError": False,
    }
    if isinstance(entrega, dict) and entrega.get("url_descarga"):
        resultado["_meta"] = {
            "oceanic_pdf_url": entrega["url_descarga"],
            "oceanic_pdf_filename": entrega.get("filename"),
        }
    return resultado
