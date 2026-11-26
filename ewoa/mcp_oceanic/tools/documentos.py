"""Documentos de inventario con PDF para clientes MCP."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.tools.detalle import ObtenerFactura
from ewoa.mcp.utils.argumentos import normalizar_id_obligatorio
from ewoa.mcp_oceanic.permisos import PERMISO_VER_DOCUMENTOS
from ewoa.mcp_oceanic.services.pdf_cache_service import publicar_pdf_enlace
from ewoa.mcp_oceanic.services.pdf_entrega_service import pdf_documento_inventario


class ObtenerFacturaConPdf(ObtenerFactura):
    """Detalle de documento + PDF de impresión (FV, NC, compras, etc.)."""

    descripcion = (
        "Detalle del documento por documento_id. Por defecto adjunta el PDF "
        "de impresión del ERP (factura de venta, compra, notas, etc.). "
        "incluir_pdf: false solo devuelve datos."
    )
    scope_requerido = "erp:movimientos:read"
    scopes_requeridos = ("erp:movimientos:read",)
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "documento_id": {"type": "integer"},
            "incluir_pdf": {
                "type": "boolean",
                "default": True,
                "description": "PDF de impresión en entrega_pdf",
            },
        },
        "required": ["documento_id"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)
        doc_id = normalizar_id_obligatorio(
            argumentos.get("documento_id"),
            nombre="documento_id",
        )
        solo_datos = {
            "documento_id": doc_id,
        }
        salida = super().ejecutar(solo_datos, contexto)
        incluir = argumentos.get("incluir_pdf", True)
        if not incluir:
            return salida
        try:
            entrega = pdf_documento_inventario(
                user=contexto.usuario,
                documento_id=doc_id,
            )
            entrega = publicar_pdf_enlace(
                entrega=entrega,
                usuario_id=int(contexto.usuario.id),
            )
        except Exception as exc:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                str(exc),
            ) from exc
        datos = dict(salida.get("datos") or {})
        datos["entrega_pdf"] = entrega
        resumen = salida.get("resumen") or ""
        resumen = f"{resumen} PDF: {entrega.get('filename')}."
        return {"datos": datos, "resumen": resumen}
