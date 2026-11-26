"""
Tabla índice token agenda en BD catálogo (default).
"""

from __future__ import annotations

from django.db import connections

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS agenda_public_token_index (
    id serial PRIMARY KEY,
    token varchar(64) NOT NULL UNIQUE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    regenerated_at timestamptz NULL,
    empresa_id integer NOT NULL UNIQUE
        REFERENCES core_suscriptorempresa(id) ON DELETE CASCADE
)
"""


def ensure_agenda_public_token_index_table(db_alias: str = "default") -> None:
    """
    Crea el índice en catálogo si falta (idempotente).
    """
    connection = connections[db_alias]
    with connection.cursor() as cursor:
        cursor.execute(_CREATE_TABLE)
