"""Tools de solo lectura (reuso MCP + SQL + catálogo informes)."""

from __future__ import annotations

from typing import Any

from ewoa.ia.services.informe_ia_resolver.catalog import INFORME_IA_CODIGOS
from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp_oceanic.permisos import PERMISO_USE_SQL, PERMISO_VER_DOCUMENTOS
from ewoa.mcp_oceanic.services.ia_bridge import ejecutar_sql_seguro


class EjecutarConsultaSql(McpTool):
    nombre = "ejecutar_consulta_sql"
    descripcion = (
        "SELECT solo sobre tablas ERP permitidas (no information_schema). "
        "Use listar_informes_disponibles para informes; no explore el esquema SQL."
    )
    scope_requerido = "erp:consultas:sql"
    permisos_requeridos = (PERMISO_USE_SQL,)
    esquema_entrada = {
        "type": "object",
        "required": ["sql"],
        "properties": {
            "sql": {"type": "string"},
            "limite_filas": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_USE_SQL)
        try:
            datos = ejecutar_sql_seguro(
                user=contexto.usuario,
                sql=argumentos.get("sql") or "",
                limite_filas=argumentos.get("limite_filas"),
            )
        except Exception as exc:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                str(exc),
            ) from exc
        total = datos.get("total_filas", 0)
        return {
            "datos": datos,
            "resumen": f"Consulta ejecutada ({total} filas).",
        }


class ListarBodegas(McpTool):
    nombre = "listar_bodegas"
    descripcion = (
        "Bodegas / puntos de venta activos (id, descripcion, prefijo). "
        "Use bodega_id o bodega_nombre en informes POS."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = ()
    esquema_entrada = {
        "type": "object",
        "properties": {
            "busqueda": {
                "type": "string",
                "description": "Filtra por texto en descripción (opcional)",
            },
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        del contexto
        from ewoa.inventory.models.bodega import Bodega

        qs = Bodega.objects.filter(activo=True).order_by("descripcion")
        busqueda = (argumentos.get("busqueda") or "").strip()
        if busqueda:
            qs = qs.filter(descripcion__icontains=busqueda)
        filas = [
            {"id": b.id, "descripcion": b.descripcion, "prefijo": b.prefijo}
            for b in qs[:200]
        ]
        return {
            "datos": {"bodegas": filas, "total": len(filas)},
            "resumen": f"{len(filas)} bodegas activas.",
        }


class ListarInformesDisponibles(McpTool):
    nombre = "listar_informes_disponibles"
    descripcion = (
        "Lista todos los informe_codigo del ERP. Cuadre de caja: pos_cuadre_caja."
    )
    scope_requerido = "erp:informes:execute"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        del argumentos, contexto
        from ewoa.mcp_oceanic.informe_codigos import etiqueta_informe
        from ewoa.mcp_oceanic.informe_pdf_rutas import listar_informes_con_pdf

        con_pdf = set(listar_informes_con_pdf())
        informes = [
            {
                "codigo": c,
                "titulo": etiqueta_informe(c),
                "pdf_mcp": c in con_pdf,
            }
            for c in INFORME_IA_CODIGOS
        ]
        ayuda_cuadre = {
            "informe_codigo": "pos_cuadre_caja",
            "filtros_requeridos": ["fecha"],
            "filtros_opcionales": ["bodega_id", "bodega_nombre"],
            "ejemplo": {
                "informe_codigo": "pos_cuadre_caja",
                "formato": "pdf",
                "filtros": {
                    "fecha": "2026-10-26",
                    "bodega_nombre": "Sucursal Norte",
                },
            },
        }
        return {
            "datos": {
                "informes": informes,
                "total": len(informes),
                "ayuda_pos_cuadre_caja": ayuda_cuadre,
            },
            "resumen": (
                f"{len(informes)} informes. Cuadre: pos_cuadre_caja + filtros.fecha."
            ),
        }


class ConsultarDocumentosAlias(McpTool):
    """Mismo comportamiento que consultar_facturas con scope documentos:read."""

    nombre = "consultar_documentos"
    descripcion = (
        "Lista documentos de inventario (venta, compra y clases relacionadas). "
        "Alias ampliado de consultar_facturas."
    )
    scope_requerido = "erp:documentos:read"
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "delegar": {
                "type": "boolean",
                "default": True,
                "description": "Usa consultar_facturas internamente.",
            },
        },
        "additionalProperties": True,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        from ewoa.mcp.registry import tools as registro_lectura
        from ewoa.mcp_oceanic.registry import tools as registro_oceanic

        original = registro_oceanic.obtener("consultar_facturas")
        if original is None:
            original = registro_lectura.obtener("consultar_facturas")
        if original is None:
            raise ErrorMcp(
                CodigoError.ERROR_INTERNO,
                "consultar_facturas no está registrado.",
            )
        # Reutiliza la implementación con los mismos argumentos.
        return original.ejecutar(argumentos, contexto)


class ListarCapacidades(McpTool):
    nombre = "listar_capacidades"
    descripcion = "Catálogo de acciones de creación e informes YAML de OceanicIA."
    scope_requerido = "erp:documentos:read"
    permisos_requeridos = ()
    esquema_entrada = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        del argumentos, contexto
        from ewoa.ia.services.action_service import IaActionService

        catalog = IaActionService._load_catalog()
        acciones = [
            {
                "nombre": nombre,
                "descripcion": cfg.get("description"),
                "categoria": cfg.get("category"),
            }
            for nombre, cfg in catalog.items()
        ]
        return {
            "datos": {"acciones": acciones},
            "resumen": f"{len(acciones)} acciones en catálogo IA.",
        }
