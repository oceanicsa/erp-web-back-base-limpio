"""Lee activación impresión directa desde BD admin (SuscriptorEmpresa)."""

from __future__ import annotations

import logging
from datetime import date
from typing import Optional

from django.db import connections

from ewoa.core.services.plan_admin_service import (
    CONFIG_IMPRESION_DIRECTA_COBRO_HABILITADO,
    _get_admin_connection_name,
)


logger = logging.getLogger(__name__)


def _impresion_directa_gratis_plataforma(cursor) -> bool:
    try:
        cursor.execute(
            """
            SELECT valor_numero FROM core_configuraciongeneral
            WHERE configuracion = %s
            """,
            [CONFIG_IMPRESION_DIRECTA_COBRO_HABILITADO],
        )
        row = cursor.fetchone()
        if row is None or row[0] is None:
            return False
        return int(row[0]) == 0
    except Exception:
        return False


def impresion_directa_cobro_comercial_habilitado_admin(
    empresa_id: Optional[int] = None,
) -> bool:
    """True si el add-on se cobra (valor_numero=1). Gratis = False."""
    _ = empresa_id
    conn_name = _get_admin_connection_name()
    if not conn_name:
        return True
    try:
        with connections[conn_name].cursor() as cursor:
            return not _impresion_directa_gratis_plataforma(cursor)
    except Exception:
        return True


def impresion_directa_gratis_plataforma_admin() -> bool:
    conn_name = _get_admin_connection_name()
    if not conn_name:
        return False
    try:
        with connections[conn_name].cursor() as cursor:
            return _impresion_directa_gratis_plataforma(cursor)
    except Exception:
        return False


def _coerce_admin_date(value):
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if hasattr(value, "date"):
        try:
            return value.date()
        except (TypeError, ValueError, AttributeError):
            return None
    return None


def empresa_tiene_impresion_directa_admin(empresa_id: Optional[int]) -> bool:
    if not empresa_id:
        return False
    conn_name = _get_admin_connection_name()
    if not conn_name:
        return False
    try:
        with connections[conn_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT impresion_directa_activo, impresion_directa_vigencia_hasta
                FROM core_suscriptorempresa
                WHERE id = %s
                """,
                [int(empresa_id)],
            )
            row = cursor.fetchone()
            if not row:
                return False
            activo, vigencia = row[0], row[1]
            if not activo:
                return False
            if _impresion_directa_gratis_plataforma(cursor):
                return True
            vigencia_date = _coerce_admin_date(vigencia)
            if vigencia_date and date.today() > vigencia_date:
                return False
            return True
    except Exception:
        logger.exception(
            "No se pudo leer impresión directa admin empresa_id=%s",
            empresa_id,
        )
        return False
