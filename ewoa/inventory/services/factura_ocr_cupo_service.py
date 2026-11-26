"""Cupo mensual compartido: lectura factura compra OCR + extracto bancario CxC."""

from __future__ import annotations

import logging
from typing import Any, List, Optional

from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_ia_db_alias
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.inventory.services.factura_ocr_admin_config_service import (
    FacturaOcrAdminConfigService,
)

logger = logging.getLogger(__name__)

# Tipos que consumen el cupo mensual factura_ocr_limite_mensual
ACTION_TYPES_CUPO_OCR: List[str] = [
    IaActionType.LECTURA_FACTURA,
    IaActionType.LECTURA_EXTRACTO,
]


class FacturaOcrCupoService:
    """Límite y consumo unificados para Vision OCR (FC compra + extracto bancario)."""

    @classmethod
    def resolver_limite_mensual(cls, user: Any) -> int:
        return FacturaOcrAdminConfigService.resolver_limite_mensual(user)

    @classmethod
    def consumo_mes(cls, db_alias: str) -> int:
        ahora = timezone.now()
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return (
            IaConsultaAuditoria.objects.using(db_alias)
            .filter(
                created_at__gte=inicio_mes,
                action_type__in=ACTION_TYPES_CUPO_OCR,
                error_message="",
                metadata__counts_for_quota=True,
            )
            .count()
        )

    @classmethod
    def estado_cupo(cls, user: Any, *, db_alias: Optional[str] = None) -> dict:
        alias = db_alias or resolve_ia_db_alias(user)
        limite = cls.resolver_limite_mensual(user)
        consumo = cls.consumo_mes(alias)
        return {
            "limite": limite,
            "consumo": consumo,
            "disponible": max(limite - consumo, 0),
        }

    @classmethod
    def verificar_disponible(cls, user: Any, *, db_alias: Optional[str] = None) -> None:
        alias = db_alias or resolve_ia_db_alias(user)
        limite = cls.resolver_limite_mensual(user)
        consumo = cls.consumo_mes(alias)
        if consumo >= limite:
            from ewoa.cxc.errors.errores_extracto_bancario import (
                ExtractoBancarioLimiteEjecucionesError,
            )

            raise ExtractoBancarioLimiteEjecucionesError(consumo=consumo, limite=limite)

    @classmethod
    def registrar_lectura_factura(
        cls,
        user: Any,
        db_alias: str,
        *,
        nombre_archivo: str,
        total_items: int,
        canal: str = IaCanal.ERP,
    ) -> None:
        cls._registrar(
            user,
            db_alias,
            action_type=IaActionType.LECTURA_FACTURA,
            pregunta=f"Lectura factura: {nombre_archivo}",
            metadata={
                "counts_for_quota": True,
                "nombre_archivo": nombre_archivo,
                "total_items": total_items,
            },
            canal=canal,
        )

    @classmethod
    def registrar_extracto_bancario(
        cls,
        user: Any,
        db_alias: str,
        *,
        nombre_archivo: str,
        tipo_archivo: str,
        total_creditos: int,
        uso_vision: bool = False,
    ) -> None:
        cls._registrar(
            user,
            db_alias,
            action_type=IaActionType.LECTURA_EXTRACTO,
            pregunta=f"Extracto bancario CxC: {nombre_archivo}",
            metadata={
                "counts_for_quota": uso_vision,
                "nombre_archivo": nombre_archivo,
                "tipo_archivo": tipo_archivo,
                "total_creditos": total_creditos,
                "uso_vision": uso_vision,
            },
        )

    @staticmethod
    def _registrar(
        user: Any,
        db_alias: str,
        *,
        action_type: str,
        pregunta: str,
        metadata: dict,
        canal: str = IaCanal.ERP,
    ) -> None:
        try:
            IaConsultaAuditoria.objects.using(db_alias).create(
                usuario=user,
                canal=canal,
                action_type=action_type,
                pregunta=pregunta,
                error_message="",
                metadata=metadata,
            )
        except Exception:
            logger.exception("Error registrando auditoría cupo OCR (%s).", action_type)
