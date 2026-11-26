"""
Cupo WhatsApp: límite en admin (SuscriptorEmpresa), consumo en BD tenant.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

from django.db import connections
from django.utils import timezone

from ewoa.core.services.admin_api_client import get_empresa_whatsapp_cupo
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name
from ewoa.inventory.models.documentos import DocumentoElectronicoEnvioWhatsapp

logger = logging.getLogger(__name__)


@dataclass
class CupoWhatsapp:
    activo: bool
    limite: Optional[int]
    consumo: int
    disponibles: Optional[int]
    puede_enviar: bool
    consumo_fuente: str = "tenant_db"
    consumo_error: str = ""


def _inicio_mes(dt: Optional[datetime] = None) -> datetime:
    ref = dt or timezone.now()
    if timezone.is_aware(ref):
        ref = timezone.localtime(ref)
    return ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def contar_envios_exitosos_periodo(using_db: Optional[str] = None) -> int:
    """
    Consumo en la BD de la empresa (envíos exitosos del mes).
    """
    inicio = _inicio_mes()
    qs = DocumentoElectronicoEnvioWhatsapp.objects.filter(
        exito=True,
        created_at__gte=inicio,
    )
    if using_db:
        qs = qs.using(using_db)
    return qs.count()


def _cupo_desde_admin_payload(data: Dict[str, Any]) -> CupoWhatsapp:
    limite = data.get("whatsapp_limite_envios_mensual")
    if limite is not None:
        try:
            limite = int(limite)
        except (TypeError, ValueError):
            limite = None
        if limite is not None and limite <= 0:
            limite = None

    consumo_raw = data.get("consumo_periodo")
    consumo = int(consumo_raw) if consumo_raw is not None else 0

    activo_raw = data.get("whatsapp_envios_activo")
    activo = bool(activo_raw) if activo_raw is not None else False

    puede_enviar_raw = data.get("puede_enviar")
    if puede_enviar_raw is not None:
        puede_enviar = bool(puede_enviar_raw)
    else:
        puede_enviar = activo
        if limite is not None:
            puede_enviar = activo and consumo < limite

    disponibles = data.get("disponibles")
    if disponibles is not None:
        try:
            disponibles = int(disponibles)
        except (TypeError, ValueError):
            disponibles = None
    elif limite is not None:
        disponibles = max(0, limite - consumo)

    return CupoWhatsapp(
        activo=activo,
        limite=limite,
        consumo=consumo,
        disponibles=disponibles,
        puede_enviar=puede_enviar,
        consumo_fuente=str(data.get("consumo_fuente") or "admin_api"),
        consumo_error=str(data.get("consumo_error") or ""),
    )


def _cupo_desde_limites(
    activo: bool,
    limite: Optional[int],
    consumo: int,
    consumo_fuente: str,
    consumo_error: str = "",
) -> CupoWhatsapp:
    disponibles = None
    if limite is not None:
        disponibles = max(0, limite - consumo)
    bloqueado_por_limite = limite is not None and consumo >= limite
    puede_enviar = activo and not bloqueado_por_limite
    return CupoWhatsapp(
        activo=activo,
        limite=limite,
        consumo=consumo,
        disponibles=disponibles,
        puede_enviar=puede_enviar,
        consumo_fuente=consumo_fuente,
        consumo_error=consumo_error,
    )


def _leer_desde_admin_db(
    empresa_id: int,
    using_db: Optional[str] = None,
) -> Optional[CupoWhatsapp]:
    """
    Igual que IaAdminConfigService._leer_desde_admin_db: límite en BD admin, consumo en
    la BD tenant del ERP.
    """
    conn_name = _get_admin_connection_name()
    if not conn_name:
        return None
    try:
        AdminDbService._ensure_admin_connection()
    except ValueError:
        pass
    try:
        with connections[conn_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT whatsapp_envios_activo, whatsapp_limite_envios_mensual
                FROM core_suscriptorempresa
                WHERE id = %s
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
    except Exception as exc:
        logger.debug(
            "Cupo WhatsApp admin DB no disponible (¿migración 0041 en admin?): %s",
            exc,
        )
        return None

    if not row:
        return None

    activo, limite = row
    limite_int = int(limite) if limite is not None else None
    if limite_int is not None and limite_int <= 0:
        limite_int = None

    adicionales = 0
    try:
        with connections[conn_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT COALESCE(SUM(envios_adquiridos), 0)
                FROM empresa_whatsapp_envio_compra
                WHERE suscriptor_empresa_id = %s
                  AND vigencia_hasta >= CURRENT_DATE
                  AND fecha_compra <= CURRENT_DATE
                """,
                [empresa_id],
            )
            ad_row = cursor.fetchone()
            adicionales = int(ad_row[0] if ad_row else 0)
    except Exception:
        adicionales = 0

    if limite_int is not None:
        limite_int = limite_int + adicionales
    elif adicionales > 0:
        limite_int = adicionales

    consumo = contar_envios_exitosos_periodo(using_db=using_db)
    return _cupo_desde_limites(
        activo=bool(activo),
        limite=limite_int,
        consumo=consumo,
        consumo_fuente="admin_db",
    )


def _cupo_sin_admin(using_db: Optional[str] = None) -> CupoWhatsapp:
    """Admin no respondió (URL/token/red).

    Bloquear envíos: no asumir activo ni sin límite.
    """
    consumo = contar_envios_exitosos_periodo(using_db=using_db)
    return CupoWhatsapp(
        activo=False,
        limite=None,
        consumo=consumo,
        disponibles=0,
        puede_enviar=False,
        consumo_fuente="admin_no_disponible",
        consumo_error=(
            "No se pudo consultar cupo WhatsApp en admin. "
            "Revise ADMIN_API_BASE_URL y ADMIN_SERVICE_TOKEN."
        ),
    )


def obtener_cupo_whatsapp(
    empresa_id: int,
    using_db: Optional[str] = None,
) -> CupoWhatsapp:
    """Límite y flags desde admin (BD o API interna); consumo en BD tenant.

    Orden igual que consultas IA: admin_db → API internal → bloqueo si falla.
    """
    cupo_db = _leer_desde_admin_db(empresa_id, using_db=using_db)
    if cupo_db is not None:
        return cupo_db

    data = get_empresa_whatsapp_cupo(empresa_id)
    if data:
        cupo = _cupo_desde_admin_payload(data)
        if cupo.consumo_fuente == "unavailable" and using_db:
            cupo.consumo = contar_envios_exitosos_periodo(using_db=using_db)
            if cupo.limite is not None:
                cupo.disponibles = max(0, cupo.limite - cupo.consumo)
                cupo.puede_enviar = cupo.activo and cupo.consumo < cupo.limite
            else:
                cupo.puede_enviar = cupo.activo
        return cupo

    return _cupo_sin_admin(using_db=using_db)
