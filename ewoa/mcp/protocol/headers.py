"""Validación de los headers HTTP del protocolo MCP.

El cliente envía ``Mcp-Method`` y ``Mcp-Name`` como espejo del cuerpo JSON-RPC para
que gateways y limitadores puedan decidir sin analizar el cuerpo. Si el espejo no
coincide con el cuerpo, la petición se rechaza: aceptarla permitiría saltarse una
política aplicada en el borde.

Esos dos headers nacieron con la revisión 2026-07-28, así que solo son obligatorios
desde ella. En las anteriores son opcionales, pero si llegan se validan igual: un
espejo que contradice al cuerpo es una contradicción en cualquier revisión.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.versiones import (
    exige_headers_espejo,
    negociar_version,
    version_declarada_en_meta,
    versiones_soportadas,
)

_PREFIJO_BASE64 = "=?base64?"
_SUFIJO_BASE64 = "?="

_METODOS_QUE_EXIGEN_NOMBRE = frozenset({"tools/call", "resources/read", "prompts/get"})

_HEADERS_DEL_PROTOCOLO = frozenset({"mcp-protocol-version", "mcp-method", "mcp-name"})


def _normalizar_claves(headers: Mapping[str, str]) -> dict[str, str]:
    """Los nombres de header son insensibles a la caja en HTTP, pero un dict no.

    Si dos grafías de la misma clave del protocolo llegan juntas, no hay forma de
    saber cuál vio el gateway, así que se rechaza en vez de elegir una. La
    ambigüedad solo importa en los headers por los que el borde decide; un
    ``Content-Type`` repetido no debe tumbar una petición MCP válida.
    """
    normalizados: dict[str, str] = {}
    for clave, valor in headers.items():
        if not isinstance(clave, str) or not isinstance(valor, str):
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                "Los nombres y valores de los headers deben ser texto.",
            )

        en_minuscula = clave.lower()
        if en_minuscula in normalizados and en_minuscula in _HEADERS_DEL_PROTOCOLO:
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                f"El header '{en_minuscula}' llegó más de una vez con distinta caja.",
            )
        normalizados[en_minuscula] = valor
    return normalizados


def decodificar_valor_header(valor: str) -> str:
    if not valor.startswith(_PREFIJO_BASE64) or not valor.endswith(_SUFIJO_BASE64):
        return valor

    codificado = valor[len(_PREFIJO_BASE64) : -len(_SUFIJO_BASE64)]
    try:
        crudo = base64.b64decode(codificado, validate=True)
    except binascii.Error as exc:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 pero no se pudo decodificar.",
        ) from exc

    # Python descarta los bits sobrantes del último grupo, así que 'YQ==', 'YR=='
    # y 'YS==' decodifican los tres a "a". Un decodificador estricto de otro
    # lenguaje rechazaría dos de los tres, y ese desacuerdo entre el borde y el
    # servidor es el que abre el hueco.
    if base64.b64encode(crudo).decode("ascii") != codificado:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 no canónico.",
        )

    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 pero no se pudo decodificar.",
        ) from exc


def _validar_espejo_de_nombre(
    normalizados: Mapping[str, str],
    metodo: str,
    nombre: str | None,
    *,
    espejo_obligatorio: bool,
) -> None:
    if metodo in _METODOS_QUE_EXIGEN_NOMBRE and not nombre:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"El método '{metodo}' exige 'name' o 'uri' en los parámetros.",
        )

    # Se decodifica antes de juzgar si llegó vacío, porque '=?base64?=' es otra
    # forma de escribir el vacío y debe dar la misma señal que un valor vacío.
    nombre_header = normalizados.get("mcp-name")
    nombre_en_header = decodificar_valor_header(nombre_header) if nombre_header else ""

    if not nombre:
        # Un espejo sin original es una contradicción, no algo que ignorar: el
        # borde pudo autorizar por ese header y aquí no correspondería a nada.
        # Vale para cualquier revisión, también para las que no lo exigen.
        if nombre_en_header:
            raise ErrorMcp(
                CodigoError.HEADERS_NO_COINCIDEN,
                "Llegó el header 'Mcp-Name' en un método que no declara nombre.",
            )
        return

    if not nombre_en_header:
        if espejo_obligatorio:
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                f"El método '{metodo}' exige el header 'Mcp-Name'.",
            )
        return

    if nombre_en_header != nombre:
        raise ErrorMcp(
            CodigoError.HEADERS_NO_COINCIDEN,
            "El header 'Mcp-Name' no coincide con el nombre del cuerpo JSON-RPC.",
        )


def validar_headers(
    headers: Mapping[str, str],
    metodo: str,
    nombre: str | None,
    parametros: dict | None = None,
) -> str:
    """Valida los headers y devuelve la versión de protocolo negociada."""
    normalizados = _normalizar_claves(headers)
    params = parametros or {}

    solicitada = normalizados.get("mcp-protocol-version")
    if not solicitada:
        solicitada = version_declarada_en_meta(params) or params.get("protocolVersion")
    if not solicitada:
        # ChatGPT y otros conectores a veces omiten el header en la primera petición
        # autenticada. Se usa una revisión con handshake y sin espejo obligatorio.
        solicitada = "2025-11-25"

    version = negociar_version(solicitada)
    espejo_obligatorio = exige_headers_espejo(version)

    metodo_header = normalizados.get("mcp-method")
    if metodo_header and metodo_header != metodo:
        raise ErrorMcp(
            CodigoError.HEADERS_NO_COINCIDEN,
            "El header 'Mcp-Method' no coincide con el método del cuerpo JSON-RPC.",
        )

    if espejo_obligatorio and not metodo_header:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"El método '{metodo}' exige el header 'Mcp-Method'.",
        )

    _validar_espejo_de_nombre(
        normalizados, metodo, nombre, espejo_obligatorio=espejo_obligatorio
    )

    return version


def validar_origin(origin: str | None, permitidos: list[str]) -> None:
    # Los clientes que no son navegador no envían 'Origin', así que exigirlo
    # rompería a los clientes MCP legítimos.
    if origin is None:
        return

    if isinstance(permitidos, str):
        # 'in' sobre una cadena compara subcadenas, así que un origen de una sola
        # letra pasaría. Ocurre al leer la lista de una variable de entorno sin
        # partirla por comas.
        raise ErrorMcp(
            CodigoError.ERROR_INTERNO,
            "La lista de orígenes permitidos está mal configurada: llegó una "
            "cadena en vez de una lista.",
        )

    if origin not in permitidos:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "Origen no permitido.",
        )
