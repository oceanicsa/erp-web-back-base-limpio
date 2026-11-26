"""
Tabla índice token tienda virtual en BD admin (default).
"""

from __future__ import annotations

from django.db import connections

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS facturacion_qr_public_token_index (
    id serial PRIMARY KEY,
    token varchar(64) NOT NULL UNIQUE,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    regenerated_at timestamptz NULL,
    empresa_id integer NOT NULL UNIQUE
        REFERENCES core_suscriptorempresa(id) ON DELETE CASCADE
)
"""
_CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS facturacion_qr_idx_active_idx
    ON facturacion_qr_public_token_index (is_active)
"""


def ensure_facturacion_qr_public_token_index_table(db_alias: str = "default") -> None:
    """
    Crea el índice en BD admin si falta (idempotente).
    """
    connection = connections[db_alias]
    with connection.cursor() as cursor:
        cursor.execute(_CREATE_TABLE)
        cursor.execute(_CREATE_INDEX)
