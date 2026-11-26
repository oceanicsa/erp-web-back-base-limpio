"""Compatibilidad con tenants cuya BD empresa puede ir detrás del modelo Django."""

from __future__ import annotations

from django.db import connections
from django.db.models import Model

_CACHE: dict[tuple[str, str], frozenset[str]] = {}


def limpiar_cache_columnas() -> None:
    _CACHE.clear()


def columnas_tabla(db_alias: str, tabla: str) -> frozenset[str]:
    """Columnas físicas de una tabla en el tenant activo (con caché por alias+tabla)."""
    clave = (db_alias, tabla)
    if clave in _CACHE:
        return _CACHE[clave]

    conexion = connections[db_alias]
    with conexion.cursor() as cursor:
        if tabla not in conexion.introspection.table_names(cursor):
            columnas: frozenset[str] = frozenset()
        else:
            columnas = frozenset(
                col.name
                for col in conexion.introspection.get_table_description(cursor, tabla)
            )

    _CACHE[clave] = columnas
    return columnas


def campos_disponibles(
    db_alias: str,
    tabla: str,
    candidatos: tuple[str, ...],
) -> tuple[str, ...]:
    columnas = columnas_tabla(db_alias, tabla)
    return tuple(c for c in candidatos if c in columnas)


def filtrar_only(
    modelo: type[Model],
    db_alias: str,
    campos: tuple[str, ...],
) -> tuple[str, ...]:
    """
    Filtra argumentos de QuerySet.only() según columnas reales del tenant.
    Incluye attnames de FK necesarios para relaciones anidadas (p. ej. tercero__descripcion).
    """
    resultado: list[str] = []
    vistas: set[str] = set()
    tabla_raiz = modelo._meta.db_table
    columnas_raiz = columnas_tabla(db_alias, tabla_raiz)

    for campo in campos:
        if "__" not in campo:
            if campo in columnas_raiz and campo not in vistas:
                resultado.append(campo)
                vistas.add(campo)
            continue

        partes = campo.split("__")
        col_rel = partes[-1]
        path = partes[:-1]

        rel_model = modelo
        for rel_name in path:
            field = rel_model._meta.get_field(rel_name)
            if not hasattr(field, "related_model"):
                rel_model = None
                break
            rel_model = field.related_model

        if rel_model is None:
            continue

        if col_rel not in columnas_tabla(db_alias, rel_model._meta.db_table):
            continue

        if campo not in vistas:
            resultado.append(campo)
            vistas.add(campo)

        _agregar_fk_attnames(modelo, db_alias, path, resultado, vistas)

    if not resultado and "id" in columnas_raiz:
        return ("id",)

    return tuple(resultado)


def _agregar_fk_attnames(
    modelo: type[Model],
    db_alias: str,
    path: list[str],
    resultado: list[str],
    vistas: set[str],
) -> None:
    current_model = modelo
    prefix: list[str] = []

    for rel_name in path:
        field = current_model._meta.get_field(rel_name)
        if not hasattr(field, "attname"):
            break

        attname = field.attname
        spec = "__".join(prefix + [attname]) if prefix else attname
        parent_cols = columnas_tabla(db_alias, current_model._meta.db_table)

        if attname in parent_cols and spec not in vistas:
            resultado.append(spec)
            vistas.add(spec)

        if not hasattr(field, "related_model"):
            break

        current_model = field.related_model
        prefix.append(rel_name)
