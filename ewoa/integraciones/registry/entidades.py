"""Metadatos de entidades (spec Pasarela v1 — fase 0 mínima).

Obligatorios declarados aquí alimentan validación estructural en push.
"""

from __future__ import annotations

from ewoa.integraciones.constants import (
    OPERACION_DOCUMENTOS_CREAR,
    OPERACION_PRODUCTOS_CREAR,
    OPERACION_RECIBOS_CAJA_CREAR,
    OPERACION_TERCEROS_CREAR,
    SCOPE_DOCUMENTOS_CREAR,
    SCOPE_DOCUMENTOS_LEER,
    SCOPE_PRODUCTOS_CREAR,
    SCOPE_PRODUCTOS_LEER,
    SCOPE_RECIBOS_CAJA_CREAR,
    SCOPE_RECIBOS_CAJA_LEER,
    SCOPE_TERCEROS_CREAR,
    SCOPE_TERCEROS_LEER,
)

ENTIDAD_PRODUCTOS = "productos"
ENTIDAD_TERCEROS = "terceros"
ENTIDAD_DOCUMENTOS = "documentos"
ENTIDAD_RECIBOS_CAJA = "recibos-caja"
ENTIDAD_RECIBOS_EGRESO = "recibos-egreso"
ENTIDAD_MOVIMIENTOS = "movimientos-contables"

ENTIDADES_ENTRADA = frozenset(
    {
        ENTIDAD_PRODUCTOS,
        ENTIDAD_TERCEROS,
        ENTIDAD_DOCUMENTOS,
        ENTIDAD_RECIBOS_CAJA,
    }
)

ENTIDADES_SALIDA = frozenset(
    {
        ENTIDAD_PRODUCTOS,
        ENTIDAD_TERCEROS,
        ENTIDAD_DOCUMENTOS,
        ENTIDAD_RECIBOS_CAJA,
    }
)

_OBLIGATORIOS: dict[str, tuple[str, ...]] = {
    ENTIDAD_DOCUMENTOS: ("tipo_documento", "numero", "fecha", "documento_items"),
    ENTIDAD_TERCEROS: (),
    ENTIDAD_PRODUCTOS: ("codigo", "descripcion"),
    ENTIDAD_RECIBOS_CAJA: ("tipo_documento", "fecha", "tercero"),
}

_OPERACION_CREAR: dict[str, str] = {
    ENTIDAD_DOCUMENTOS: OPERACION_DOCUMENTOS_CREAR,
    ENTIDAD_TERCEROS: OPERACION_TERCEROS_CREAR,
    ENTIDAD_PRODUCTOS: OPERACION_PRODUCTOS_CREAR,
    ENTIDAD_RECIBOS_CAJA: OPERACION_RECIBOS_CAJA_CREAR,
}

_SCOPE_CREAR: dict[str, str] = {
    ENTIDAD_DOCUMENTOS: SCOPE_DOCUMENTOS_CREAR,
    ENTIDAD_TERCEROS: SCOPE_TERCEROS_CREAR,
    ENTIDAD_PRODUCTOS: SCOPE_PRODUCTOS_CREAR,
    ENTIDAD_RECIBOS_CAJA: SCOPE_RECIBOS_CAJA_CREAR,
}

_SCOPE_LEER: dict[str, str] = {
    ENTIDAD_DOCUMENTOS: SCOPE_DOCUMENTOS_LEER,
    ENTIDAD_TERCEROS: SCOPE_TERCEROS_LEER,
    ENTIDAD_PRODUCTOS: SCOPE_PRODUCTOS_LEER,
    ENTIDAD_RECIBOS_CAJA: SCOPE_RECIBOS_CAJA_LEER,
}


def es_entidad_entrada_valida(entidad: str) -> bool:
    return entidad in ENTIDADES_ENTRADA


def es_entidad_salida_valida(entidad: str) -> bool:
    return entidad in ENTIDADES_SALIDA


def entidad_a_operacion_crear(entidad: str) -> str | None:
    return _OPERACION_CREAR.get(entidad)


def entidad_a_scope_crear(entidad: str) -> str | None:
    return _SCOPE_CREAR.get(entidad)


def entidad_a_scope_leer(entidad: str) -> str | None:
    return _SCOPE_LEER.get(entidad)


def obligatorios_entidad(entidad: str) -> tuple[str, ...]:
    return _OBLIGATORIOS.get(entidad, ())
