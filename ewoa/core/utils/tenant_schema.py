"""
Utilidades para detectar esquema tenant incompleto durante migrate en background.

Tras el bootstrap rápido el usuario puede entrar antes de que termine el migrate
completo; algunas tablas existen con columnas parciales y el ORM fallaría.
"""

from __future__ import annotations

from django.db.utils import ProgrammingError
from rest_framework.response import Response

from ewoa.users.utils import company_db_column_exists, company_db_table_exists

TENANT_SETUP_PENDING_HEADER = "X-Tenant-Setup-Pending"

# Columna añadida en inventory 0054; sirve de proxy de esquema ORM actual de TipoDocumento.
TIPO_DOCUMENTO_SCHEMA_MARKER_COLUMN = "uuid"


def resolve_company_db_alias(user) -> str:
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return "default"
    try:
        from ewoa.core.services.company_db_resolver import (
            resolve_company_db_alias as resolve_tenant_alias,
        )

        return resolve_tenant_alias(int(empresa_id)) or "default"
    except Exception:
        return "default"


def is_tipo_documento_schema_ready(db_alias: str) -> bool:
    """True si inp_tipo_documento tiene el esquema esperado por el modelo actual."""
    if not company_db_table_exists(db_alias, "inp_tipo_documento"):
        return False
    return company_db_column_exists(
        db_alias,
        "inp_tipo_documento",
        TIPO_DOCUMENTO_SCHEMA_MARKER_COLUMN,
    )


def is_tenant_inventory_setup_pending(user) -> bool:
    """True mientras el migrate en background no terminó el esquema de inventario."""
    db_alias = resolve_company_db_alias(user)
    return not is_tipo_documento_schema_ready(db_alias)


def empty_list_while_tenant_setup_response() -> Response:
    """Respuesta vacía no bloqueante mientras termina el provisionamiento del tenant."""
    return Response(
        [],
        headers={TENANT_SETUP_PENDING_HEADER: "true"},
    )


def run_tenant_query_safely(db_alias: str, fn, *, default=None):
    """
    Ejecuta ``fn()`` capturando ProgrammingError por esquema incompleto.
    Cierra la conexión tenant para no dejar la transacción abortada (ATOMIC_REQUESTS).
    """
    from ewoa.users.utils import reset_company_db_connection

    try:
        return fn()
    except ProgrammingError:
        reset_company_db_connection(db_alias)
        return default
