"""
Transacciones atómicas en la BD tenant (empresa), requeridas para select_for_update.
"""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable, TypeVar

from django.db import connections, transaction

from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.core.services.company_db_resolver import (
    CompanyDbResolver,
    get_company_db_name,
)

F = TypeVar("F", bound=Callable[..., Any])


def _extract_user(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any | None:
    """Obtiene el primer user autenticado encontrado en args/kwargs."""
    candidate = kwargs.get("user")
    if getattr(candidate, "is_authenticated", False):
        return candidate
    for arg in args:
        if getattr(arg, "is_authenticated", False):
            return arg
    return None


def resolve_tenant_db_alias(user: Any | None = None) -> str:
    """Alias de BD empresa: user.empresa_id, thread local o default."""
    return resolve_ia_db_alias(user)


def _force_reconnect(conn) -> None:
    try:
        conn.close()
    except Exception:
        pass
    conn.ensure_connection()


def ensure_db_alias_connection(db_alias: str) -> None:
    """Reabre el alias si PgBouncer dejó el socket cerrado."""
    if db_alias not in connections:
        return
    conn = connections[db_alias]
    # Dentro de atomic no cerrar: get_qr_service_user + agenda pública
    if conn.in_atomic_block:
        conn.ensure_connection()
        return
    conn.close_if_unusable_or_obsolete()
    if conn.connection is not None and not conn.is_usable():
        _force_reconnect(conn)
        return
    conn.ensure_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        _force_reconnect(conn)


def ensure_tenant_db_connection(user: Any | None = None) -> str:
    """Asegura conexión activa al alias tenant antes de transacciones."""
    db_alias = resolve_tenant_db_alias(user)
    ensure_db_alias_connection(db_alias)
    return db_alias


def ensure_tenant_and_catalog_connections(user: Any | None = None) -> str:
    """Tenant (ORM empresa) + default (users.User vive en catálogo)."""
    db_alias = ensure_tenant_db_connection(user)
    ensure_db_alias_connection("default")
    return db_alias


def resolve_ia_db_alias(user: Any | None = None) -> str:
    """
    BD tenant para OceanicIA (chat, auditoría y cupo deben coincidir).

    Prioriza ``user.empresa_id`` (estable tras llamadas HTTP al microservicio);
    luego el alias del middleware; por último ``default``.
    """
    if user is not None:
        empresa_id = getattr(user, "empresa_id", None)
        if empresa_id:
            db_alias = get_company_db_name(empresa_id)
            if db_alias and db_alias in connections:
                return db_alias
    current = get_current_db_name()
    if current and current in connections:
        return current
    empresa = get_current_empresa()
    if empresa is not None:
        db_alias = get_company_db_name(empresa.id)
        if db_alias and db_alias in connections:
            return db_alias
        db_alias = CompanyDbResolver.resolve_company_db(empresa.id)
        if db_alias and db_alias in connections:
            return db_alias
    return "default"


def atomic_tenant(func: F) -> F:
    """Decorador: transaction.atomic(using=BD tenant del request/usuario)."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        user = _extract_user(args, kwargs)
        db_alias = resolve_tenant_db_alias(user)
        with transaction.atomic(using=db_alias):
            return func(*args, **kwargs)

    return wrapper  # type: ignore[return-value]


def atomic_tenant_from_context(func: F) -> F:
    """
    Igual que atomic_tenant pero sin asumir user en args[0]
    (servicios que no reciben usuario explícito).
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        with transaction.atomic(using=resolve_tenant_db_alias()):
            return func(*args, **kwargs)

    return wrapper  # type: ignore[return-value]
