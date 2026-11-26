"""Enlaces temporales de PDF generados por MCP."""

from __future__ import annotations

from typing import Any

from ewoa.ia.services.pdf_enlace_service import (
    enriquecer_entrega_mcp,
    obtener_registro_pdf,
    pdf_bytes_desde_registro,
)


def publicar_pdf_enlace(
    *, entrega: dict[str, Any], usuario_id: int
) -> dict[str, Any]:
    return enriquecer_entrega_mcp(entrega, usuario_id)


def obtener_pdf_cache(token: str) -> dict[str, Any] | None:
    return obtener_registro_pdf(token)


def pdf_bytes_desde_cache(registro: dict[str, Any]) -> bytes:
    return pdf_bytes_desde_registro(registro)
