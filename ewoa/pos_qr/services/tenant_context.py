"""
Contexto de tenant para peticiones públicas QR (sin usuario autenticado).
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import (
    CompanyDbResolver,
    get_company_db_name,
)

logger = logging.getLogger(__name__)


def _pytest_uses_default_company_db() -> bool:
    """True solo en pytest / manage.py test (BD tenant = default)."""
    if "pytest" in sys.modules:
        return True
    argv = sys.argv
    return len(argv) > 1 and argv[1] == "test"


def bind_tenant_context_for_empresa(empresa: SuscriptorEmpresa) -> str:
    """
    Fija empresa y alias de BD en thread locals para el router multi-tenant.
    Devuelve el alias (ej. empresa_15).
    """
    from ewoa.core.middleware import _thread_locals

    # Pytest no provisiona empresa_{id}: el tenant es la fila y la BD es default.
    if _pytest_uses_default_company_db():
        db_alias = "default"
    else:
        db_alias = get_company_db_name(empresa.id)
        if not db_alias:
            db_alias = CompanyDbResolver.resolve_company_db(empresa.id)
    _thread_locals.current_empresa = empresa
    _thread_locals.current_db_name = db_alias
    _thread_locals.current_user = None
    return db_alias


def clear_qr_tenant_context() -> None:
    from ewoa.core.middleware import _thread_locals

    _thread_locals.current_empresa = None
    _thread_locals.current_db_name = None


def get_empresa_from_admin(empresa_id: int) -> Optional[SuscriptorEmpresa]:
    return (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa_id, activo=True)
        .select_related("suscriptor")
        .first()
    )
