"""
Usuario de servicio para operaciones POS ejecutadas desde pedidos QR (auditoría).
"""

from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.db.utils import InterfaceError, OperationalError

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import (
    ensure_db_alias_connection,
    ensure_tenant_and_catalog_connections,
)
from ewoa.pos_qr.errors.errores_qr_order import QrOrderConfigError

logger = logging.getLogger(__name__)

CONFIG_POS_QR_SERVICE_USER = "pos_qr_usuario_servicio"


def _sync_qr_service_user_to_tenant(user) -> None:
    """Replica users_user en BD empresa (FK audit_logentry, DocumentoPago.usuario)."""
    try:
        from ewoa.users.utils import sync_user_to_company_db

        sync_user_to_company_db(user)
    except Exception:
        logger.warning(
            "Sync usuario servicio QR a tenant omitido (user_id=%s empresa_id=%s)",
            getattr(user, "pk", None),
            getattr(user, "empresa_id", None),
            exc_info=True,
        )


def _catalog_user_first(qs):
    """User vive siempre en default; reintento si PgBouncer cerró el socket."""
    for attempt in range(2):
        try:
            return qs.using("default").first()
        except (InterfaceError, OperationalError):
            if attempt == 0:
                ensure_db_alias_connection("default")
                continue
            raise
    return None


def get_qr_service_user(*, empresa_id: int):
    """
    Usuario con permisos de inventario/POS que ejecuta documentos QR.
    Configurar en ConfiguracionGeneral: pos_qr_usuario_servicio = <user_id>.
    """
    ensure_tenant_and_catalog_connections(None)
    User = get_user_model()
    user_id = ConfiguracionGeneral.get_int(CONFIG_POS_QR_SERVICE_USER, default=None)
    if user_id:
        user = _catalog_user_first(
            User.objects.filter(pk=user_id, is_active=True)
        )
        if user:
            _sync_qr_service_user_to_tenant(user)
            return user

    user = _catalog_user_first(
        User.objects.filter(is_active=True, empresa_id=empresa_id).order_by("id")
    )
    if user:
        _sync_qr_service_user_to_tenant(user)
        return user

    raise QrOrderConfigError(
        detail={
            "message": "Pedidos QR no configurados",
            "errors": [
                {
                    "code": "QRORD_010",
                    "message": "No hay usuario de servicio QR configurado",
                    "solution": (
                        f"Configure {CONFIG_POS_QR_SERVICE_USER} en configuración general "
                        "con el ID de un usuario activo de la empresa"
                    ),
                    "field": "pos_qr_usuario_servicio",
                }
            ],
        }
    )
