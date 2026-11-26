"""
Registro de nombres de BD PostgreSQL (bd_schema) eliminados o irreconexibles.

Módulo independiente (sin importar middleware/routers) para evitar imports circulares.
"""

from __future__ import annotations

import threading
from typing import Iterator, Optional

_dead_db_schemas: set[str] = set()
_dead_db_lock = threading.Lock()

_REDIS_KEY_PREFIX = "dead_db_schema:"
_REDIS_TTL_SECONDS = 86400


def _schema_suffix(schema: str) -> str:
    return f"{_REDIS_KEY_PREFIX}{str(schema).strip()}"


def _delete_dead_keys_in_redis(schema: Optional[str] = None) -> int:
    """Borra claves dead_db_schema (incluye prefijo :1: de django-redis)."""
    deleted = 0
    try:
        from django_redis import get_redis_connection

        redis_conn = get_redis_connection("default")
        if schema:
            pattern = f"*{_schema_suffix(schema)}"
        else:
            pattern = f"*{_REDIS_KEY_PREFIX}*"
        for key in redis_conn.scan_iter(match=pattern, count=200):
            redis_conn.delete(key)
            deleted += 1
    except Exception:
        pass
    return deleted


def mark_db_schema_dead(schema: Optional[str]) -> None:
    """Registra un nombre de BD PostgreSQL (bd_schema) como eliminado o inutilizable."""
    if not schema:
        return
    normalized = str(schema).strip()
    if not normalized:
        return
    with _dead_db_lock:
        _dead_db_schemas.add(normalized)
    try:
        from django.core.cache import cache

        cache.set(f"{_REDIS_KEY_PREFIX}{normalized}", 1, timeout=_REDIS_TTL_SECONDS)
    except Exception:
        # Fallback explícito a Redis para evitar depender del backend de cache.
        try:
            from django_redis import get_redis_connection

            redis_conn = get_redis_connection("default")
            redis_conn.set(
                f"{_REDIS_KEY_PREFIX}{normalized}",
                1,
                ex=_REDIS_TTL_SECONDS,
            )
        except Exception:
            pass


def clear_db_schema_dead(schema: Optional[str]) -> None:
    """Quita marca muerta tras reconectar bien (p. ej. falso positivo en Redis testing)."""
    if not schema:
        return
    normalized = str(schema).strip()
    if not normalized:
        return
    with _dead_db_lock:
        _dead_db_schemas.discard(normalized)
    try:
        from django.core.cache import cache

        cache.delete(_schema_suffix(normalized))
    except Exception:
        pass
    _delete_dead_keys_in_redis(normalized)


def clear_all_dead_db_schema_marks() -> list[str]:
    """Quita todas las marcas muertas en proceso y Redis (soporte / cron)."""
    with _dead_db_lock:
        schemas = sorted(_dead_db_schemas)
        _dead_db_schemas.clear()
    _delete_dead_keys_in_redis(None)
    try:
        from django.core.cache import cache

        for schema in iter_dead_db_schemas_from_cache():
            cache.delete(_schema_suffix(schema))
    except Exception:
        pass
    return schemas


def iter_dead_db_schemas_from_cache() -> Iterator[str]:
    """Nombres bd_schema marcados en Redis (sin duplicar prefijos de clave)."""
    seen: set[str] = set()
    try:
        from django_redis import get_redis_connection

        redis_conn = get_redis_connection("default")
        for key in redis_conn.scan_iter(match=f"*{_REDIS_KEY_PREFIX}*", count=500):
            raw = key.decode("utf-8") if isinstance(key, bytes) else str(key)
            if _REDIS_KEY_PREFIX not in raw:
                continue
            schema = raw.split(_REDIS_KEY_PREFIX, 1)[-1].strip()
            if schema and schema not in seen:
                seen.add(schema)
                yield schema
    except Exception:
        return
    with _dead_db_lock:
        for schema in _dead_db_schemas:
            if schema not in seen:
                yield schema


def _dead_mark_in_shared_cache(normalized: str) -> bool:
    """True si Redis/cache compartido aún tiene la marca (no solo memoria del worker)."""
    try:
        from django.core.cache import cache

        if cache.get(f"{_REDIS_KEY_PREFIX}{normalized}"):
            return True
    except Exception:
        pass
    try:
        from django_redis import get_redis_connection

        redis_conn = get_redis_connection("default")
        if redis_conn.get(f"{_REDIS_KEY_PREFIX}{normalized}"):
            return True
    except Exception:
        pass
    return False


def is_db_schema_dead(schema: Optional[str]) -> bool:
    """True si este nombre de BD Postgres está marcado como muerto (proceso y/o cache compartido)."""
    if not schema:
        return False
    normalized = str(schema).strip()
    if not normalized:
        return False
    in_shared = _dead_mark_in_shared_cache(normalized)
    with _dead_db_lock:
        in_local = normalized in _dead_db_schemas
        if in_local and not in_shared:
            _dead_db_schemas.discard(normalized)
            return False
        if in_shared:
            _dead_db_schemas.add(normalized)
            return True
        return in_local
