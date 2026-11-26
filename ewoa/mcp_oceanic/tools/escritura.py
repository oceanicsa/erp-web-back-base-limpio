"""Tools de escritura con confirmación."""

from __future__ import annotations

from typing import Any

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp_oceanic.permisos import (
    PERMISO_ADD_DOCUMENTO,
    PERMISO_ADD_PRODUCTO,
    PERMISO_ADD_TERCERO,
    PERMISO_DELETE_DOCUMENTO,
)
from ewoa.mcp_oceanic.services.documento_escritura_service import anular_documento
from ewoa.mcp_oceanic.services.ia_bridge import ejecutar_creacion
from ewoa.mcp_oceanic.tools.base_escritura import ConfirmacionEscrituraMixin


def _manejar_ia_error(exc: Exception) -> ErrorMcp:
    return ErrorMcp(
        CodigoError.PARAMETROS_INVALIDOS,
        str(getattr(exc, "motivo", None) or exc),
    )


class CrearTercero(ConfirmacionEscrituraMixin, McpTool):
    nombre = "crear_tercero"
    descripcion = (
        "Crea un tercero (POST /api/terceros/). Usa NIT/cédula y nombre; "
        "no pidas docType ni ids de catálogo (el ERP los infiere)."
    )
    scope_requerido = "erp:terceros:write"
    permisos_requeridos = (PERMISO_ADD_TERCERO,)
    esquema_entrada = {
        "type": "object",
        "required": ["payload"],
        "properties": {
            "payload": {"type": "object"},
            "confirmado": {"type": "boolean", "default": False},
            "token_confirmacion": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_ADD_TERCERO)

        def _preview() -> dict[str, Any]:
            return ejecutar_creacion(
                user=contexto.usuario,
                action_name="crear_tercero",
                params={"payload": argumentos.get("payload") or {}},
                confirmado=False,
            )

        def _run(payload: dict[str, Any]) -> dict[str, Any]:
            return ejecutar_creacion(
                user=contexto.usuario,
                action_name="crear_tercero",
                params=payload,
                confirmado=True,
            )

        try:
            if not argumentos.get("confirmado"):
                preview = _preview()
                return self._flujo_confirmacion(
                    contexto=contexto,
                    argumentos=argumentos,
                    preview=preview,
                    ejecutar=lambda p: _run(
                        {"payload": p.get("payload") or argumentos.get("payload")}
                    ),
                )
            token = (argumentos.get("token_confirmacion") or "").strip()
            from ewoa.mcp_oceanic.services.confirmacion_service import (
                consumir_token_confirmacion,
            )

            payload = consumir_token_confirmacion(
                usuario_id=contexto.usuario.id,
                tool=self.nombre,
                token=token,
            )
            resultado = _run(payload)
            return {
                "datos": resultado,
                "resumen": str(resultado.get("message") or "Tercero creado."),
            }
        except IaAccionNoEjecutableError as exc:
            raise _manejar_ia_error(exc) from exc


class CrearProducto(ConfirmacionEscrituraMixin, McpTool):
    nombre = "crear_producto"
    descripcion = (
        "Crea un producto (POST /api/productos/). IVA (%), tipo de "
        "contabilización, unidad, grupo y subgrupo por nombre; no pidas "
        "ids de catálogo al usuario."
    )
    scope_requerido = "erp:productos:write"
    permisos_requeridos = (PERMISO_ADD_PRODUCTO,)
    esquema_entrada = {
        "type": "object",
        "required": ["payload"],
        "properties": {
            "payload": {"type": "object"},
            "confirmado": {"type": "boolean", "default": False},
            "token_confirmacion": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_ADD_PRODUCTO)
        params_base = {"payload": argumentos.get("payload") or {}}

        try:
            if not argumentos.get("confirmado"):
                preview = ejecutar_creacion(
                    user=contexto.usuario,
                    action_name="crear_producto",
                    params=params_base,
                    confirmado=False,
                )
                return self._flujo_confirmacion(
                    contexto=contexto,
                    argumentos=argumentos,
                    preview=preview,
                    ejecutar=lambda p: ejecutar_creacion(
                        user=contexto.usuario,
                        action_name="crear_producto",
                        params=p,
                        confirmado=True,
                    ),
                )
            from ewoa.mcp_oceanic.services.confirmacion_service import (
                consumir_token_confirmacion,
            )

            payload = consumir_token_confirmacion(
                usuario_id=contexto.usuario.id,
                tool=self.nombre,
                token=(argumentos.get("token_confirmacion") or "").strip(),
            )
            resultado = ejecutar_creacion(
                user=contexto.usuario,
                action_name="crear_producto",
                params=payload,
                confirmado=True,
            )
            return {
                "datos": resultado,
                "resumen": str(resultado.get("message") or "Producto creado."),
            }
        except IaAccionNoEjecutableError as exc:
            raise _manejar_ia_error(exc) from exc


class CrearDocumento(ConfirmacionEscrituraMixin, McpTool):
    nombre = "crear_documento"
    descripcion = (
        "Crea documento de inventario (crear_factura_venta / compra). "
        "Tercero, vendedor, bodega, productos y forma de pago por nombre; "
        "tipo_de_documento por código o descripción (FV, factura venta)."
    )
    scope_requerido = "erp:documentos:write"
    permisos_requeridos = (PERMISO_ADD_DOCUMENTO,)
    esquema_entrada = {
        "type": "object",
        "required": ["action_name"],
        "properties": {
            "action_name": {
                "type": "string",
                "enum": ["crear_factura_venta", "crear_factura_compra"],
            },
            "params": {"type": "object"},
            "confirmado": {"type": "boolean", "default": False},
            "token_confirmacion": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_ADD_DOCUMENTO)
        action = argumentos.get("action_name") or ""
        params = dict(argumentos.get("params") or {})

        try:
            if not argumentos.get("confirmado"):
                preview = ejecutar_creacion(
                    user=contexto.usuario,
                    action_name=action,
                    params=params,
                    confirmado=False,
                )
                return self._flujo_confirmacion(
                    contexto=contexto,
                    argumentos=argumentos,
                    preview=preview,
                    ejecutar=lambda p: ejecutar_creacion(
                        user=contexto.usuario,
                        action_name=p.get("action_name") or action,
                        params=p.get("params") or params,
                        confirmado=True,
                    ),
                )
            from ewoa.mcp_oceanic.services.confirmacion_service import (
                consumir_token_confirmacion,
            )

            payload = consumir_token_confirmacion(
                usuario_id=contexto.usuario.id,
                tool=self.nombre,
                token=(argumentos.get("token_confirmacion") or "").strip(),
            )
            resultado = ejecutar_creacion(
                user=contexto.usuario,
                action_name=payload.get("action_name") or action,
                params=payload.get("params") or params,
                confirmado=True,
            )
            return {
                "datos": resultado,
                "resumen": str(resultado.get("message") or "Documento creado."),
            }
        except IaAccionNoEjecutableError as exc:
            raise _manejar_ia_error(exc) from exc


class AnularDocumento(ConfirmacionEscrituraMixin, McpTool):
    nombre = "anular_documento"
    descripcion = (
        "Anula un documento. Usa referencia PRE-1523 o prefijo + "
        "numero_documento; documento_id solo si ya lo conoces."
    )
    scope_requerido = "erp:documentos:write"
    permisos_requeridos = (PERMISO_DELETE_DOCUMENTO,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "documento_id": {"type": "integer"},
            "referencia": {
                "type": "string",
                "description": "Ej. PRE-1523 (prefijo-número)",
            },
            "prefijo": {"type": "string"},
            "numero_documento": {"type": "integer"},
            "tipo_de_documento": {
                "type": "string",
                "description": "Código o nombre del tipo si hay ambigüedad",
            },
            "confirmado": {"type": "boolean", "default": False},
            "token_confirmacion": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_DELETE_DOCUMENTO)
        from ewoa.ia.services.documento_ia_resolver import (
            resolver_documento_id_anulacion,
        )

        doc_id = resolver_documento_id_anulacion(argumentos)

        if not argumentos.get("confirmado"):
            preview = {
                "documento_id": doc_id,
                "accion": "anular",
            }
            return self._flujo_confirmacion(
                contexto=contexto,
                argumentos=argumentos,
                preview=preview,
                ejecutar=lambda _: anular_documento(
                    user=contexto.usuario, documento_id=doc_id
                ),
            )

        from ewoa.mcp_oceanic.services.confirmacion_service import (
            consumir_token_confirmacion,
        )

        consumir_token_confirmacion(
            usuario_id=contexto.usuario.id,
            tool=self.nombre,
            token=(argumentos.get("token_confirmacion") or "").strip(),
        )
        resultado = anular_documento(user=contexto.usuario, documento_id=doc_id)
        return {
            "datos": resultado,
            "resumen": "Documento anulado.",
        }
