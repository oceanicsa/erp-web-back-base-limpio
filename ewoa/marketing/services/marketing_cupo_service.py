"""
Cupo del módulo Servicio al Cliente.

Límite mensual: default global (admin) con override por empresa.
Tope diario: configuración tenant; vacío = default global.
El consumo se cuenta en la BD de la empresa.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from django.conf import settings
from django.db import connections
from django.utils import timezone

from ewoa.core.services.admin_api_client import get_empresa_marketing_cupo
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.envio import EnvioMarketing

logger = logging.getLogger(__name__)


@dataclass
class CupoMarketing:
    activo: bool
    limite: Optional[int]
    consumo: int
    consumo_dia: int
    tope_diario: Optional[int]
    disponibles: Optional[int]
    puede_enviar: bool
    funcionalidades: Dict[str, bool] = field(default_factory=dict)
    consumo_fuente: str = "tenant_db"
    consumo_error: str = ""
    permitir_excedente: bool = False
    precio_excedente_por_mil: Optional[float] = None
    excedentes_mes: int = 0

    def funcionalidad_activa(self, nombre: str) -> bool:
        return bool(self.funcionalidades.get(nombre, False))


def _inicio_mes(dt: Optional[datetime] = None) -> datetime:
    ref = dt or timezone.now()
    if timezone.is_aware(ref):
        ref = timezone.localtime(ref)
    return ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _inicio_dia(dt: Optional[datetime] = None) -> datetime:
    ref = dt or timezone.now()
    if timezone.is_aware(ref):
        ref = timezone.localtime(ref)
    return ref.replace(hour=0, minute=0, second=0, microsecond=0)


def contar_envios_exitosos_mes(using_db: Optional[str] = None) -> int:
    qs = EnvioMarketing.objects.filter(exito=True, created_at__gte=_inicio_mes())
    if using_db:
        qs = qs.using(using_db)
    return qs.count()


def contar_envios_exitosos_dia(using_db: Optional[str] = None) -> int:
    qs = EnvioMarketing.objects.filter(exito=True, created_at__gte=_inicio_dia())
    if using_db:
        qs = qs.using(using_db)
    return qs.count()


def contar_envios_excedentes_mes(using_db: Optional[str] = None) -> int:
    qs = EnvioMarketing.objects.filter(
        exito=True, es_excedente=True, created_at__gte=_inicio_mes()
    )
    if using_db:
        qs = qs.using(using_db)
    return qs.count()


def _normalizar_limite(valor: Any) -> Optional[int]:
    if valor is None:
        return None
    try:
        limite = int(valor)
    except (TypeError, ValueError):
        return None
    return limite if limite > 0 else None


def _limite_default_sistema() -> Optional[int]:
    raw = getattr(settings, "MARKETING_LIMITE_MENSUAL_DEFAULT", None)
    if raw is None:
        return None
    try:
        limite = int(raw)
    except (TypeError, ValueError):
        return None
    return limite if limite > 0 else None


def _tope_diario_default_sistema() -> Optional[int]:
    raw = getattr(settings, "MARKETING_TOPE_DIARIO_DEFAULT", None)
    if raw is None:
        return None
    try:
        tope = int(raw)
    except (TypeError, ValueError):
        return None
    return tope if tope > 0 else None


def _funcionalidades_desde_payload(
    data: Dict[str, Any],
    config: ConfiguracionMarketing,
) -> Dict[str, bool]:
    payload = data.get("funcionalidades")
    if isinstance(payload, dict):
        return {
            "fecha_especial": bool(payload.get("fecha_especial", False)),
            "te_extranamos": bool(payload.get("te_extranamos", False)),
            "cupones_visitas": bool(payload.get("cupones_visitas", False)),
        }
    return _funcionalidades_desde_config(config)


def _funcionalidades_desde_config(config: ConfiguracionMarketing) -> Dict[str, bool]:
    """Todas las funcionalidades activas si el módulo está habilitado para la empresa."""
    return {
        "fecha_especial": True,
        "te_extranamos": True,
        "cupones_visitas": True,
    }


def _resolver_tope_diario_tenant(config: ConfiguracionMarketing) -> Optional[int]:
    return _tope_diario_default_sistema()


def _cupo_desde_limites(
    activo: bool,
    limite: Optional[int],
    tope_diario: Optional[int],
    consumo: int,
    consumo_dia: int,
    funcionalidades: Dict[str, bool],
    consumo_fuente: str,
    consumo_error: str = "",
    using_db: Optional[str] = None,
    permitir_excedente: bool = False,
    precio_excedente_por_mil: Optional[float] = None,
) -> CupoMarketing:
    excedentes = contar_envios_excedentes_mes(using_db=using_db)
    disponibles = None if limite is None else max(0, limite - consumo)
    bloqueado_por_limite = limite is not None and consumo >= limite
    bloqueado_por_dia = tope_diario is not None and consumo_dia >= tope_diario
    return CupoMarketing(
        activo=activo,
        limite=limite,
        consumo=consumo,
        consumo_dia=consumo_dia,
        tope_diario=tope_diario,
        disponibles=disponibles,
        puede_enviar=activo
        and not bloqueado_por_dia
        and (not bloqueado_por_limite or permitir_excedente),
        funcionalidades=funcionalidades,
        consumo_fuente=consumo_fuente,
        consumo_error=consumo_error,
        permitir_excedente=permitir_excedente,
        precio_excedente_por_mil=precio_excedente_por_mil,
        excedentes_mes=excedentes,
    )


def _leer_excedente_desde_admin_db(
    cursor,
    empresa_id: int,
) -> Tuple[bool, Optional[float]]:
    """Lee permitir_excedente del plan activo vía BD admin."""
    try:
        cursor.execute(
            """
            SELECT plm.permitir_excedente, plm.precio_excedente_por_mil
            FROM core_empresarenovacionplan erp
            INNER JOIN core_plansuscripcionlimitemarketing plm
                ON plm.plan_id = erp.plan_id
            WHERE erp.suscriptor_empresa_id = %s AND erp.estado = 1
            ORDER BY erp.id DESC
            LIMIT 1
            """,
            [empresa_id],
        )
        row = cursor.fetchone()
    except Exception as exc:
        logger.debug(
            "Excedente marketing en admin DB no disponible: %s",
            exc,
        )
        return False, None
    if not row:
        return False, None
    permitir_excedente, precio = row
    return bool(permitir_excedente), float(precio) if precio is not None else None


def _leer_desde_admin_db(
    empresa_id: int,
    using_db: Optional[str] = None,
) -> Optional[CupoMarketing]:
    """Límite y activación desde admin; consumo y tope diario en tenant."""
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
                SELECT marketing_activo, marketing_limite_envios_mensual
                FROM core_suscriptorempresa
                WHERE id = %s
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
            if not row:
                return None

            activo_empresa, limite_empresa = row
            permitir_excedente, precio_excedente = _leer_excedente_desde_admin_db(
                cursor, empresa_id
            )
    except Exception as exc:
        logger.debug(
            "Cupo de marketing en admin DB no disponible: %s",
            exc,
        )
        return None

    config = ConfiguracionMarketing.obtener()
    activo = True if activo_empresa is None else bool(activo_empresa)
    limite = (
        _normalizar_limite(limite_empresa)
        if limite_empresa is not None
        else _limite_default_sistema()
    )

    return _cupo_desde_limites(
        activo=activo,
        limite=limite,
        tope_diario=_resolver_tope_diario_tenant(config),
        consumo=contar_envios_exitosos_mes(using_db=using_db),
        consumo_dia=contar_envios_exitosos_dia(using_db=using_db),
        funcionalidades=_funcionalidades_desde_config(config),
        consumo_fuente="admin_db",
        using_db=using_db,
        permitir_excedente=permitir_excedente,
        precio_excedente_por_mil=precio_excedente,
    )


def _cupo_desde_admin_payload(
    data: Dict[str, Any],
    using_db: Optional[str] = None,
) -> CupoMarketing:
    consumo = data.get("consumo_periodo")
    consumo_dia = data.get("consumo_dia")
    if consumo is None:
        consumo = contar_envios_exitosos_mes(using_db=using_db)
    if consumo_dia is None:
        consumo_dia = contar_envios_exitosos_dia(using_db=using_db)

    config = ConfiguracionMarketing.obtener()
    limite_payload = _normalizar_limite(data.get("marketing_limite_envios_mensual"))
    tope_payload = _normalizar_limite(data.get("tope_diario_correos"))
    permitir_excedente = bool(data.get("permitir_excedente", False))
    precio_raw = data.get("precio_excedente_por_mil")
    precio_excedente = (
        float(precio_raw)
        if precio_raw is not None and str(precio_raw).strip() != ""
        else None
    )

    return _cupo_desde_limites(
        activo=bool(data.get("marketing_activo", True)),
        limite=(
            limite_payload if limite_payload is not None else _limite_default_sistema()
        ),
        tope_diario=(
            tope_payload
            if tope_payload is not None
            else _resolver_tope_diario_tenant(config)
        ),
        consumo=int(consumo),
        consumo_dia=int(consumo_dia),
        funcionalidades=_funcionalidades_desde_payload(data, config),
        consumo_fuente=str(data.get("consumo_fuente") or "admin_api"),
        consumo_error=str(data.get("consumo_error") or ""),
        using_db=using_db,
        permitir_excedente=permitir_excedente,
        precio_excedente_por_mil=precio_excedente,
    )


def _cupo_sin_admin(using_db: Optional[str] = None) -> CupoMarketing:
    """Admin inalcanzable: no asumir nada y bloquear envíos."""
    config = ConfiguracionMarketing.obtener()
    return _cupo_desde_limites(
        activo=False,
        limite=None,
        tope_diario=_resolver_tope_diario_tenant(config),
        consumo=contar_envios_exitosos_mes(using_db=using_db),
        consumo_dia=contar_envios_exitosos_dia(using_db=using_db),
        funcionalidades=_funcionalidades_desde_config(config),
        consumo_fuente="admin_no_disponible",
        consumo_error=(
            "No se pudo consultar el cupo de marketing en admin. "
            "Revise ADMIN_API_BASE_URL y ADMIN_SERVICE_TOKEN."
        ),
        using_db=using_db,
    )


def obtener_cupo_marketing(
    empresa_id: int,
    using_db: Optional[str] = None,
) -> CupoMarketing:
    """Orden de resolución: BD admin → API interna → bloqueo."""
    cupo_db = _leer_desde_admin_db(empresa_id, using_db=using_db)
    if cupo_db is not None:
        return cupo_db

    data = get_empresa_marketing_cupo(empresa_id)
    if data:
        return _cupo_desde_admin_payload(data, using_db=using_db)

    return _cupo_sin_admin(using_db=using_db)
