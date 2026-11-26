"""Lectura de cupo y activación de lectura factura OCR desde admin externo."""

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
class FacturaOcrAdminConfig:
    activo: bool
    limite_mensual: Optional[int]
    fuente: str


class FacturaOcrAdminConfigService:
    @staticmethod
    def _parse_limite_mensual(valor) -> Optional[int]:
        if valor is None:
            return None
        try:
            return int(valor)
        except (TypeError, ValueError):
            logger.warning("Límite factura OCR inválido: %r", valor)
            return None

    @staticmethod
    def _empresa_id_from_user(user) -> Optional[int]:
        return getattr(user, "empresa_id", None)

    @classmethod
    def obtener_config(cls, user) -> FacturaOcrAdminConfig:
        empresa_id = cls._empresa_id_from_user(user)
        if not empresa_id:
            return FacturaOcrAdminConfig(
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

        return FacturaOcrAdminConfig(
            activo=True,
            limite_mensual=cls._limite_fallback_settings(),
            fuente="fallback",
        )

    @classmethod
    def _leer_desde_admin_db(cls, empresa_id: int) -> Optional[FacturaOcrAdminConfig]:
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
                    SELECT factura_ocr_activo, factura_ocr_limite_mensual
                    FROM core_suscriptorempresa
                    WHERE id = %s
                    """,
                    [empresa_id],
                )
                row = cursor.fetchone()
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.debug(
                "Config factura OCR admin DB no disponible (¿migración 0061?): %s", exc
            )
            return None

        if not row:
            return None

        activo, limite = row
        return FacturaOcrAdminConfig(
            activo=bool(activo),
            limite_mensual=cls._parse_limite_mensual(limite),
            fuente="admin_db",
        )

    @classmethod
    def _leer_desde_admin_api(cls, empresa_id: int) -> Optional[FacturaOcrAdminConfig]:
        base = (getattr(settings, "ADMIN_API_BASE_URL", "") or "").rstrip("/")
        token = (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
        if not base or not token:
            return None
        url = _admin_api_url(f"internal/empresas/{empresa_id}/factura-ocr-cupo/")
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
                "No se pudo leer config factura OCR desde admin API: %s", exc
            )
            return None

        limite = data.get("factura_ocr_limite_mensual")
        return FacturaOcrAdminConfig(
            activo=bool(data.get("factura_ocr_activo", True)),
            limite_mensual=cls._parse_limite_mensual(limite),
            fuente="admin_api",
        )

    @staticmethod
    def _limite_fallback_settings() -> Optional[int]:
        raw = getattr(settings, "FACTURA_OCR_LIMITE_MENSUAL_DEFAULT", None)
        if raw is None:
            return 10
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 10

    @classmethod
    def resolver_limite_mensual(cls, user) -> int:
        config = cls.obtener_config(user)
        if config.limite_mensual is not None and config.limite_mensual > 0:
            return config.limite_mensual
        fallback = cls._limite_fallback_settings()
        return fallback if fallback is not None else 10

    @classmethod
    def obtener_config_para_empresa(cls, empresa_id: int) -> FacturaOcrAdminConfig:
        """Config OCR del tenant (cron/servicios sin request de usuario)."""

        class _EmpresaContext:
            def __init__(self, eid: int) -> None:
                self.empresa_id = eid

        return cls.obtener_config(_EmpresaContext(empresa_id))

    @classmethod
    def esta_activo(cls, user) -> bool:
        return cls.obtener_config(user).activo
