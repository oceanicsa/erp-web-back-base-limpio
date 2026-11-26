"""Normaliza FKs de catálogo en payloads IA/MCP (nombres, no ids técnicos)."""

from __future__ import annotations

from typing import Any

from ewoa.ia.services.fk_resolver_service import (
    es_fk_numerica,
    resolver_forma_pago_fk,
    resolver_grupo_fk,
    resolver_subgrupo_fk,
    resolver_unidad_medida_fk,
)

_ALIASES_PRODUCTO: tuple[tuple[str, str], ...] = (
    ("unidad_medida_nombre", "unidad_medida"),
    ("grupo_nombre", "grupo"),
    ("subgrupo_nombre", "subgrupo"),
)

_ALIASES_DOCUMENTO: tuple[tuple[str, str], ...] = (
    ("forma_pago", "forma_de_pago"),
    ("forma_pago_nombre", "forma_de_pago"),
    ("forma_de_pago_nombre", "forma_de_pago"),
)


def _mover_aliases(raw: dict[str, Any], pares: tuple[tuple[str, str], ...]) -> None:
    for origen, destino in pares:
        if origen not in raw:
            continue
        if raw.get(destino) not in (None, ""):
            raw.pop(origen, None)
            continue
        raw[destino] = raw.pop(origen)


def _resolver_campo_si_texto(
    raw: dict[str, Any], campo: str, resolver: Any
) -> None:
    valor = raw.get(campo)
    if valor in (None, "") or es_fk_numerica(valor):
        if valor not in (None, "") and es_fk_numerica(valor):
            raw[campo] = resolver(valor)
        return
    raw[campo] = resolver(valor)


def normalizar_catalogos_producto_en_payload(raw: dict[str, Any]) -> None:
    _mover_aliases(raw, _ALIASES_PRODUCTO)
    _resolver_campo_si_texto(raw, "unidad_medida", resolver_unidad_medida_fk)
    _resolver_campo_si_texto(raw, "grupo", resolver_grupo_fk)
    _resolver_campo_si_texto(raw, "subgrupo", resolver_subgrupo_fk)


def normalizar_catalogos_documento_en_payload(documento: dict[str, Any]) -> None:
    _mover_aliases(documento, _ALIASES_DOCUMENTO)
    if documento.get("forma_de_pago_id") not in (None, ""):
        if documento.get("forma_de_pago") in (None, ""):
            documento["forma_de_pago"] = documento.pop("forma_de_pago_id")
        else:
            documento.pop("forma_de_pago_id", None)
    _resolver_campo_si_texto(
        documento, "forma_de_pago", resolver_forma_pago_fk
    )


def normalizar_aliases_item_factura(item: dict[str, Any]) -> None:
    if item.get("producto") in (None, ""):
        for clave in (
            "producto_nombre",
            "producto_descripcion",
            "producto_codigo",
        ):
            if item.get(clave) not in (None, ""):
                item["producto"] = item.pop(clave)
                break
    if item.get("bodega") in (None, ""):
        for clave in ("bodega_nombre", "bodega_prefijo", "bodega_descripcion"):
            if item.get(clave) not in (None, ""):
                item["bodega"] = item.pop(clave)
                break
