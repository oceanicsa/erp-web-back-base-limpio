"""Lectura de cupo análisis IA informes desde admin (independiente de OceanicIA)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import requests
from django.conf import settings
from django.db import connections

from ewoa.core.services.admin_api_client import _admin_api_url
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name

logger = logging.getLogger(__name__)


@dataclass
class InformeIaAdminConfig:
    activo: bool
    limite_mensual: Optional[int]
    fuente: str


class InformeIaAdminConfigService:
    @staticmethod
    def _parse_limite_mensual(valor) -> Optional[int]:
        if valor is None:
            return None
        try:
            return int(valor)
        except (TypeError, ValueError):
            logger.warning("Límite informe IA inválido: %r", valor)
            return None

    @staticmethod
    def _empresa_id_from_user(user) -> Optional[int]:
        return getattr(user, "empresa_id", None)

    @classmethod
    def obtener_config(cls, user) -> InformeIaAdminConfig:
        empresa_id = cls._empresa_id_from_user(user)
        if not empresa_id:
            return InformeIaAdminConfig(
                activo=False,
                limite_mensual=cls._limite_fallback_settings(),
                fuente="sin_empresa",
            )

        config_api = cls._leer_desde_admin_api(empresa_id)
        if config_api is not None:
            return config_api

        config_db = cls._leer_desde_admin_db(empresa_id)
        if config_db is not None:
            return config_db

        return InformeIaAdminConfig(
            activo=False,
            limite_mensual=cls._limite_fallback_settings(),
            fuente="fallback",
        )

    @classmethod
    def _leer_desde_admin_db(cls, empresa_id: int) -> Optional[InformeIaAdminConfig]:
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
                    SELECT informe_ia_activo, informe_ia_limite_mensual
                    FROM core_suscriptorempresa
                    WHERE id = %s
                    """,
                    [empresa_id],
                )
                row = cursor.fetchone()
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.debug(
                "Config informe IA admin DB no disponible (¿migración 0085?): %s",
                exc,
            )
            return None

        if not row:
            return None

        activo, limite = row
        return InformeIaAdminConfig(
            activo=bool(activo),
            limite_mensual=cls._parse_limite_mensual(limite),
            fuente="admin_db",
        )

    @classmethod
    def _leer_desde_admin_api(cls, empresa_id: int) -> Optional[InformeIaAdminConfig]:
        base = (getattr(settings, "ADMIN_API_BASE_URL", "") or "").rstrip("/")
        token = (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
        if not base or not token:
            return None
        url = _admin_api_url(f"internal/empresas/{empresa_id}/informe-ia-cupo/")
        try:
            response = requests.get(
                url,
                headers={
                    "Accept": "application/json",
                    "X-Erp-Service-Token": token,
                    "Authorization": f"Bearer {token}",
                },
                timeout=15,
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            logger.warning(
                "No se pudo leer config informe IA desde admin API: %s", exc
            )
            return None

        limite = data.get("informe_ia_limite_mensual")
        return InformeIaAdminConfig(
            activo=bool(data.get("informe_ia_activo", False)),
            limite_mensual=cls._parse_limite_mensual(limite),
            fuente="admin_api",
        )

    @staticmethod
    def _limite_fallback_settings() -> Optional[int]:
        raw = getattr(settings, "INFORME_IA_LIMITE_MENSUAL_DEFAULT", None)
        if raw is None:
            return 10
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 10
