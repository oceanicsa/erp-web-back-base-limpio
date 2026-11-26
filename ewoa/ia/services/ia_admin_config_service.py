"""Lectura de cupo y activación IA desde ERP default o admin externo (OP-001 / OP-002)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Optional

from django.conf import settings
from django.db import connections
from django.utils import timezone

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.admin_api_client import get_empresa_consultas_ia_config
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name

logger = logging.getLogger(__name__)


@dataclass
class IaAdminConfig:
    activo: bool
    limite_mensual: Optional[int]
    vigencia_hasta: Optional[date]
    vigencia_vencida: bool
    fuente: str


class IaAdminConfigService:
    @staticmethod
    def _empresa_id_from_user(user) -> Optional[int]:
        return getattr(user, "empresa_id", None)

    @classmethod
    def obtener_config(cls, user) -> IaAdminConfig:
        empresa_id = cls._empresa_id_from_user(user)
        if not empresa_id:
            return IaAdminConfig(
                activo=False,
                limite_mensual=None,
                vigencia_hasta=None,
                vigencia_vencida=False,
                fuente="sin_empresa",
            )

        # La configuración comercial (vigencia, límite, activo) se define en admin.
        # erp_default puede quedar desactualizado si solo se editó en admin-front.
        config_api = cls._leer_desde_admin_api(empresa_id)
        if config_api is not None:
            return config_api

        config_db = cls._leer_desde_admin_db(empresa_id)
        if config_db is not None:
            return config_db

        local_config = cls._leer_desde_erp_default(empresa_id)
        if local_config is not None:
            return local_config

        return IaAdminConfig(
            activo=False,
            limite_mensual=cls._limite_fallback_settings(),
            vigencia_hasta=None,
            vigencia_vencida=False,
            fuente="fallback",
        )

    @classmethod
    def _leer_desde_erp_default(cls, empresa_id: int) -> Optional[IaAdminConfig]:
        try:
            empresa = (
                # pylint: disable=no-member
                SuscriptorEmpresa.objects.using("default")
                .filter(pk=empresa_id)
                .only(
                    "ia_consultas_activo",
                    "ia_limite_consultas_mensual",
                    "ia_consultas_vigencia_hasta",
                )
                .first()
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.debug("No se pudo leer config IA desde ERP default: %s", exc)
            return None

        if not empresa:
            return None

        vigencia_date = empresa.ia_consultas_vigencia_hasta
        hoy = timezone.localdate()
        return IaAdminConfig(
            activo=bool(empresa.ia_consultas_activo),
            limite_mensual=empresa.ia_limite_consultas_mensual,
            vigencia_hasta=vigencia_date,
            vigencia_vencida=bool(vigencia_date and vigencia_date < hoy),
            fuente="erp_default",
        )

    @classmethod
    def _leer_desde_admin_db(cls, empresa_id: int) -> Optional[IaAdminConfig]:
        conn_name = _get_admin_connection_name()
        if not conn_name:
            return None
        try:
            # pylint: disable=protected-access
            AdminDbService._ensure_admin_connection()
        except ValueError:
            pass
        try:
            with connections[conn_name].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        ia_consultas_activo,
                        ia_limite_consultas_mensual,
                        ia_consultas_vigencia_hasta
                    FROM core_suscriptorempresa
                    WHERE id = %s
                    """,
                    [empresa_id],
                )
                row = cursor.fetchone()
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.debug("Config IA admin DB no disponible (¿migración 0038?): %s", exc)
            return None

        if not row:
            return None

        activo, limite, vigencia = row
        vigencia_date = vigencia if isinstance(vigencia, date) else None
        hoy = timezone.localdate()
        adicionales = 0
        try:
            with connections[conn_name].cursor() as cursor2:
                cursor2.execute(
                    """
                    SELECT COALESCE(SUM(consultas_adquiridas), 0)
                    FROM empresa_ia_consulta_compra
                    WHERE suscriptor_empresa_id = %s
                      AND fecha_compra <= CURRENT_DATE
                      AND vigencia_hasta >= CURRENT_DATE
                    """,
                    [empresa_id],
                )
                ad_row = cursor2.fetchone()
                adicionales = int(ad_row[0] if ad_row else 0)
        except Exception:  # pylint: disable=broad-exception-caught
            adicionales = 0

        limite_int = int(limite) if limite is not None else None
        if limite_int is not None:
            limite_efectivo = limite_int + adicionales
        elif adicionales > 0:
            limite_efectivo = adicionales
        else:
            limite_efectivo = None

        return IaAdminConfig(
            activo=bool(activo),
            limite_mensual=limite_efectivo,
            vigencia_hasta=vigencia_date,
            vigencia_vencida=bool(vigencia_date and vigencia_date < hoy),
            fuente="admin_db",
        )

    @classmethod
    def _leer_desde_admin_api(cls, empresa_id: int) -> Optional[IaAdminConfig]:
        data = get_empresa_consultas_ia_config(empresa_id)
        if not data:
            return None

        vigencia_raw = data.get("ia_consultas_vigencia_hasta")
        vigencia_date = None
        if vigencia_raw:
            vigencia_date = date.fromisoformat(str(vigencia_raw)[:10])
        hoy = timezone.localdate()
        limite = data.get("ia_limite_consultas_mensual")
        return IaAdminConfig(
            activo=bool(data.get("ia_consultas_activo")),
            limite_mensual=int(limite) if limite is not None else None,
            vigencia_hasta=vigencia_date,
            vigencia_vencida=bool(vigencia_date and vigencia_date < hoy),
            fuente="admin_api",
        )

    @staticmethod
    def _limite_fallback_settings() -> Optional[int]:
        raw = getattr(settings, "IA_LIMITE_MENSUAL_DEFAULT", None)
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None
