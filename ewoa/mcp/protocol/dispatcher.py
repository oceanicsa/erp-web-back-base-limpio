"""Enrutado de métodos JSON-RPC a sus manejadores."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import PROTOCOL_VERSION
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp, ErrorScopeFaltante
from ewoa.mcp.protocol.versiones import (
    negociar_version,
    version_declarada_en_meta,
    versiones_soportadas,
)
from ewoa.mcp.registry import resources as registro_resources
from ewoa.mcp.registry import tools as registro_tools


def _manejar_tools_list(_parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    disponibles = registro_tools.listar_para(contexto.scopes)
    return {"tools": [tool.a_declaracion() for tool in disponibles]}


def _manejar_resources_list(
    _parametros: dict[str, Any], contexto: Any
) -> dict[str, Any]:
    disponibles = registro_resources.listar_para(contexto.scopes)
    return {"resources": [recurso.a_declaracion() for recurso in disponibles]}


def _manejar_resources_read(
    parametros: dict[str, Any], contexto: Any
) -> dict[str, Any]:
    uri = parametros.get("uri")
    recurso = registro_resources.obtener(uri) if uri else None

    if recurso is None:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"No existe el resource '{uri}'.",
            datos={"uri_desconocida": uri},
        )

    for scope in recurso.scopes_necesarios():
        if scope not in contexto.scopes:
            raise ErrorScopeFaltante(scope)

    for permiso in recurso.permisos_requeridos:
        contexto.exigir_permiso(permiso)

    return {"contents": [recurso.a_contenido(contexto)]}


def _manejar_prompts_list(
    _parametros: dict[str, Any], _contexto: Any
) -> dict[str, Any]:
    return {"prompts": []}


def _manejar_tools_call(parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    nombre = parametros.get("name")
    tool = registro_tools.obtener(nombre) if nombre else None

    if tool is None:
        # No es METODO_NO_ENCONTRADO: el método RPC existe y lo que falla es el
        # valor de 'params.name'. Ese código sale como 404, reservado al método
        # que el servidor no implementa, y aquí desorientaría al cliente.
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"No existe el tool '{nombre}'.",
            datos={"tool_desconocido": nombre},
        )

    for scope in tool.scopes_necesarios():
        if scope not in contexto.scopes:
            raise ErrorScopeFaltante(scope)

    for permiso in tool.permisos_requeridos:
        contexto.exigir_permiso(permiso)

    salida = tool.ejecutar(parametros.get("arguments") or {}, contexto)

    return {
        "content": [{"type": "text", "text": salida["resumen"]}],
        "structuredContent": salida["datos"],
        "isError": False,
    }


def _capacidades() -> dict[str, Any]:
    return {
        "tools": {"listChanged": False},
        "resources": {"subscribe": False, "listChanged": False},
        "prompts": {"listChanged": False},
    }


def _informacion_del_servidor() -> dict[str, Any]:
    return {"name": "oceanic-erp", "title": "Oceanic ERP", "version": "1.0.0"}


_INSTRUCCIONES_SERVIDOR = (
    "Oceanic ERP (solo lectura). Flujo recomendado: buscar → obtener → analizar. "
    "Tools búsqueda: buscar_productos, buscar_terceros, consultar_facturas, "
    "consultar_cartera, listar_formas_pago, listar_vendedores, consultar_existencias. "
    "Tools detalle: obtener_producto, obtener_factura, obtener_tercero. "
    "Tools análisis: analizar_documentos, analizar_productos, analizar_cartera, "
    "analizar_terceros, analizar_vendedores, analizar_formas_pago. "
    "Todos los listados soportan offset/limite. consultar_facturas incluye totales. "
    "Resources: erp://productos, erp://terceros, erp://vendedores, erp://formas-pago, "
    "erp://facturas-venta, erp://facturas-compra, erp://cartera-cxc, erp://cartera-cxp, "
    "erp://existencias. Resuelve entidades por texto antes de filtrar por ID. "
    "Regla estricta: no crear, editar, borrar ni registrar datos en el ERP. "
    "Si el usuario pide alta de registros (por ejemplo un producto), rechaza la "
    "solicitud sin pedir datos ni plantillas: indica solo que la conexión es solo "
    "lectura."
)


def _respuesta_descubrimiento(parametros: dict[str, Any]) -> dict[str, Any]:
    meta_version = version_declarada_en_meta(parametros)
    protocol_version = (
        negociar_version(meta_version) if meta_version else PROTOCOL_VERSION
    )
    return {
        "protocolVersion": protocol_version,
        "supportedVersions": versiones_soportadas(),
        "capabilities": _capacidades(),
        "serverInfo": _informacion_del_servidor(),
        "instructions": _INSTRUCCIONES_SERVIDOR,
    }


def _manejar_initialize(parametros: dict[str, Any], _contexto: Any) -> dict[str, Any]:
    """Handshake de las revisiones anteriores a 2026-07-28.

    No se emite ``Mcp-Session-Id``: operar sin sesión es válido y mantiene el
    servidor sin estado también para los clientes antiguos.
    """
    solicitada = parametros.get("protocolVersion") or PROTOCOL_VERSION
    base = _respuesta_descubrimiento(parametros)
    base["protocolVersion"] = negociar_version(solicitada)
    return base


def _manejar_initialized(_parametros: dict[str, Any], _contexto: Any) -> dict[str, Any]:
    """Cierre del handshake antiguo. Llega como notificación, así que no se responde."""
    return {}


def _manejar_server_discover(
    parametros: dict[str, Any], _contexto: Any
) -> dict[str, Any]:
    """Sustituto opcional del handshake en la revisión sin estado."""
    return _respuesta_descubrimiento(parametros)


_MANEJADORES = {
    "initialize": _manejar_initialize,
    "notifications/initialized": _manejar_initialized,
    "server/discover": _manejar_server_discover,
    "tools/list": _manejar_tools_list,
    "tools/call": _manejar_tools_call,
    "resources/list": _manejar_resources_list,
    "resources/read": _manejar_resources_read,
    "prompts/list": _manejar_prompts_list,
}


def despachar(metodo: str, parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    manejador = _MANEJADORES.get(metodo)

    if manejador is None:
        raise ErrorMcp(
            CodigoError.METODO_NO_ENCONTRADO,
            f"No existe el método '{metodo}'.",
        )

    return manejador(parametros, contexto)
