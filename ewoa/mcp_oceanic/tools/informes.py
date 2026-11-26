"""Tools de informes y PDF."""

from __future__ import annotations

from typing import Any

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.informe_ia_resolver.resolver import InformeIaDatosResolver
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp_oceanic.permisos import PERMISO_VER_DOCUMENTOS
from ewoa.mcp_oceanic.services.ia_bridge import ejecutar_accion_catalogo
from ewoa.mcp_oceanic.informe_codigos import normalizar_codigo_accion
from ewoa.mcp_oceanic.informe_filtros import (
    enriquecer_filtros_informe,
    exigir_fecha_cuadre,
    extraer_filtros_desde_argumentos,
)
from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioDiaNoExisteInformeError,
)
from ewoa.mcp_oceanic.informe_pdf_rutas import ruta_pdf_informe
from ewoa.mcp_oceanic.services.pdf_cache_service import publicar_pdf_enlace
from ewoa.mcp_oceanic.services.pdf_entrega_service import (
    pdf_desde_endpoint_interno,
    pdf_documento_inventario,
    pdf_informe_por_codigo,
)


def _detalle_error_pos(exc: Exception) -> str:
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        errores = detail.get("errors") or []
        if errores and isinstance(errores[0], dict):
            msg = errores[0].get("message")
            sol = errores[0].get("solution")
            if msg and sol:
                return f"{msg} {sol}"
            if msg:
                return str(msg)
    return str(exc)


class ObtenerDocumentoPdf(McpTool):
    nombre = "obtener_documento_pdf"
    descripcion = (
        "Solo el PDF de impresión (cualquier documento inventario). "
        "Para datos + PDF use obtener_factura con documento_id."
    )
    scope_requerido = "erp:documentos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "required": ["documento_id"],
        "properties": {"documento_id": {"type": "integer"}},
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)
        doc_id = int(argumentos.get("documento_id") or 0)
        try:
            entrega = pdf_documento_inventario(
                user=contexto.usuario, documento_id=doc_id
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
        return {
            "datos": {"documento_id": doc_id, "entrega_pdf": entrega},
            "resumen": f"PDF generado ({entrega.get('filename')}).",
        }


class EjecutarAccionInforme(McpTool):
    nombre = "ejecutar_accion_informe"
    descripcion = (
        "PDF de informes del catálogo IA. Cuadre de caja: action_name "
        "pos_cuadre_caja_pdf (alias cuadre_caja_pdf). Params: fecha, "
        "bodega_nombre o bodega_id. Devuelve entrega_pdf en base64."
    )
    scope_requerido = "erp:informes:execute"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "required": ["action_name"],
        "properties": {
            "action_name": {"type": "string"},
            "params": {"type": "object"},
            "fecha": {"type": "string"},
            "bodega_nombre": {"type": "string"},
            "bodega_id": {"type": "integer"},
        },
        "additionalProperties": True,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)
        action_raw = argumentos.get("action_name") or ""
        action = normalizar_codigo_accion(action_raw)
        params = enriquecer_filtros_informe(
            extraer_filtros_desde_argumentos(argumentos)
        )
        if action in ("pos_cuadre_caja_pdf",):
            exigir_fecha_cuadre(params)
        try:
            resolution = ejecutar_accion_catalogo(
                user=contexto.usuario,
                action_name=action,
                params=params,
                confirmado=True,
            )
        except IaAccionNoEjecutableError as exc:
            raise ErrorMcp(CodigoError.PARAMETROS_INVALIDOS, str(exc)) from exc

        if resolution.missing_params:
            faltan = ", ".join(resolution.missing_params)
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"Faltan params obligatorios: {faltan}. "
                "Cuadre caja: fecha (AAAA-MM-DD), opcional bodega_nombre.",
            )

        datos: dict[str, Any] = {
            "accion": action,
            "accion_solicitada": action_raw,
            "ejecutada": resolution.executed,
            "resultado": resolution.result,
        }
        if resolution.endpoint and resolution.method == "GET":
            try:
                entrega = pdf_desde_endpoint_interno(
                    user=contexto.usuario,
                    endpoint=resolution.endpoint,
                    method=resolution.method,
                    params=resolution.provided_params,
                )
                datos["entrega_pdf"] = publicar_pdf_enlace(
                    entrega=entrega,
                    usuario_id=int(contexto.usuario.id),
                )
            except IaAccionNoEjecutableError:
                pass
        return {
            "datos": datos,
            "resumen": resolution.result_message or f"Acción {action} procesada.",
        }


class GenerarInforme(McpTool):
    nombre = "generar_informe"
    descripcion = (
        "Informe ERP: datos tabulares + PDF. formato datos_y_pdf (defecto si "
        "hay PDF), pdf o datos. entrega_pdf incluye pdf_base64 y url_descarga. "
        "Cuadre: pos_cuadre_caja, filtros.fecha obligatoria."
    )
    scope_requerido = "erp:informes:execute"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "required": ["informe_codigo"],
        "properties": {
            "informe_codigo": {"type": "string"},
            "filtros": {
                "type": "object",
                "description": "fecha (obligatoria), bodega_nombre o bodega_id",
            },
            "formato": {
                "type": "string",
                "enum": ["datos", "pdf", "datos_y_pdf"],
                "description": "datos_y_pdf adjunta entrega_pdf cuando exista ruta",
            },
            "fecha": {
                "type": "string",
                "description": "Alternativa a filtros.fecha (AAAA-MM-DD)",
            },
            "bodega_nombre": {"type": "string"},
            "bodega_id": {"type": "integer"},
        },
        "additionalProperties": True,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)
        from ewoa.mcp_oceanic.informe_codigos import normalizar_codigo_informe

        codigo_raw = (argumentos.get("informe_codigo") or "").strip()
        codigo = normalizar_codigo_informe(codigo_raw)
        filtros = enriquecer_filtros_informe(
            extraer_filtros_desde_argumentos(argumentos)
        )
        if codigo == "pos_cuadre_caja":
            exigir_fecha_cuadre(filtros)
        tiene_pdf = ruta_pdf_informe(codigo) is not None
        formato = (argumentos.get("formato") or "").strip().lower()
        if not formato:
            formato = "datos_y_pdf" if tiene_pdf else "datos"
        solo_pdf = formato == "pdf"
        con_pdf = formato in ("pdf", "datos_y_pdf") and tiene_pdf
        carga: dict[str, Any] = {
            "informe_codigo": codigo,
            "codigo_solicitado": codigo_raw,
            "pdf_disponible": tiene_pdf,
        }
        datos: Any = None
        if not solo_pdf:
            try:
                datos = InformeIaDatosResolver.resolver(
                    request=None,
                    user=contexto.usuario,
                    informe_codigo=codigo,
                    filtros=filtros,
                )
            except PosControlDiarioDatosError as exc:
                raise ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    _detalle_error_pos(exc),
                ) from exc
            except PosControlDiarioDiaNoExisteInformeError as exc:
                raise ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    _detalle_error_pos(exc),
                ) from exc
            except Exception as exc:
                raise ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    str(exc),
                ) from exc
            if isinstance(datos, dict):
                carga.update(datos)
            else:
                carga["resultado"] = datos
        if con_pdf:
            try:
                entrega = pdf_informe_por_codigo(
                    user=contexto.usuario,
                    informe_codigo=codigo,
                    filtros=filtros,
                )
                entrega = publicar_pdf_enlace(
                    entrega=entrega,
                    usuario_id=int(contexto.usuario.id),
                )
                carga["entrega_pdf"] = entrega
            except PosControlDiarioDatosError as exc:
                raise ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    _detalle_error_pos(exc),
                ) from exc
            except PosControlDiarioDiaNoExisteInformeError as exc:
                raise ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    _detalle_error_pos(exc),
                ) from exc
            except Exception as exc:
                if solo_pdf:
                    raise ErrorMcp(
                        CodigoError.PARAMETROS_INVALIDOS,
                        str(exc),
                    ) from exc
                carga["error_pdf"] = str(exc)
        resumen = f"Informe «{codigo}»"
        if carga.get("entrega_pdf"):
            resumen += " con PDF"
        elif not solo_pdf:
            resumen += " (datos)"
        return {"datos": carga, "resumen": resumen + "."}
