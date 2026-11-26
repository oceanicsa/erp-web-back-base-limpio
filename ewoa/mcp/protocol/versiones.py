"""Negociación de la revisión del protocolo.

Se admiten tres revisiones porque los clientes comerciales van por detrás de la
especificación: cuando esto se escribió, Claude todavía anunciaba soporte para
las de 2025 mientras la de 2026-07-28 estaba en despliegue.

La diferencia que importa entre ellas es el transporte. Hasta 2025-11-25 hay
handshake ``initialize`` y no existen los headers espejo. Desde 2026-07-28 no hay
handshake, el protocolo es sin estado y los headers espejo son obligatorios.
"""

from __future__ import annotations

import re
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from ewoa.mcp.constants import VERSIONES_ACEPTADAS
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

VERSION_SIN_HANDSHAKE = "2026-07-28"

CLAVE_VERSION_EN_META = "io.modelcontextprotocol/protocolVersion"

_FORMATO_DE_REVISION = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Se comprueba todo el conjunto al importar, no en cada llamada: así el fallo
# sale al arrancar y no en la primera petición que toque una revisión concreta.
# El orden entre revisiones se decide comparando texto, y una revisión llamada
# '1.0' se ordenaría por debajo de 2026-07-28: quedaría clasificada como
# antigua y volvería opcionales los headers espejo, sin que nada avisara.
_mal_formadas = sorted(
    v for v in VERSIONES_ACEPTADAS if not _FORMATO_DE_REVISION.match(v)
)
if _mal_formadas:
    raise ImproperlyConfigured(
        f"Revisiones con esquema de nombre inesperado: {', '.join(_mal_formadas)}. "
        "El orden entre revisiones se compara como texto y solo es correcto con "
        "fechas ISO de ancho fijo."
    )


def versiones_soportadas() -> list[str]:
    return sorted(VERSIONES_ACEPTADAS)


def negociar_version(solicitada: str) -> str:
    if solicitada not in VERSIONES_ACEPTADAS:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"Versión de protocolo no soportada: '{solicitada}'.",
            datos={"versiones_soportadas": versiones_soportadas()},
        )
    return solicitada


def exige_headers_espejo(version: str) -> bool:
    """``Mcp-Method`` y ``Mcp-Name`` nacieron con la revisión sin handshake."""
    return version >= VERSION_SIN_HANDSHAKE


def tiene_handshake(version: str) -> bool:
    return version < VERSION_SIN_HANDSHAKE


def version_declarada_en_meta(parametros: dict[str, Any]) -> str | None:
    meta = parametros.get("_meta")
    if not isinstance(meta, dict):
        return None

    declarada = meta.get(CLAVE_VERSION_EN_META)
    return declarada if isinstance(declarada, str) else None
