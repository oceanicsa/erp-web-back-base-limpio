"""Control de cupo mensual de consultas IA (lectura ERP default/admin + consumo local)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_ia_db_alias
from ewoa.ia.errors.errores_ia import (
    IaCupoAgotadoError,
    IaFuncionalidadNoHabilitadaError,
    IaVigenciaVencidaError,
)
from ewoa.ia.models.auditoria import IaActionType, IaConsultaAuditoria
from ewoa.ia.services.ia_admin_config_service import IaAdminConfigService

logger = logging.getLogger(__name__)

_MENSAJE_CUPO_AGOTADO = (
    "Ha excedido el límite de preguntas permitido este mes. "
    "Si desea continuar la conversación, por favor contacte a comercial."
)
_MENSAJE_VIGENCIA_VENCIDA = (
    "El periodo de consultas IA ha vencido. "
    "Contacte a comercial o soporte para renovar su cupo."
)
_MENSAJE_PLAN_INACTIVO = (
    "Esta funcionalidad de IA no está habilitada en tu plan actual. "
    "Por favor contacta a tu asesor comercial para activarla "
    f"{getattr(settings, 'IA_CONTACTO_COMERCIAL', '3173669047')}."
)


@dataclass
class IaQuotaStatus:
    habilitado: bool
    limite_mensual: Optional[int]
    consumo_periodo: int
    disponibles: Optional[int]
    bloqueado: bool
    mensaje: str
    vigencia_hasta: Optional[str] = None
    fuente_limite: str = ""


class IaQuotaService:
    """
    Consumo: auditorías ejecutables en el mes calendario actual (BD tenant).
    Límite y activación: ERP default o admin ``ia_limite_consultas_mensual`` / ``ia_consultas_activo``.
    """

    @staticmethod
    def consumo_mes_actual(*, user: AbstractUser | None = None) -> int:
        ahora = timezone.now()
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ejecutables = (
            IaActionType.SQL,
            IaActionType.DASHBOARD,
            IaActionType.REPORT,
            IaActionType.DOCUMENTO,
            IaActionType.CHAT,
        )
        db_alias = resolve_ia_db_alias(user)
        # Solo counts_for_quota=True. No usar exclude() sobre claves JSON
        # ausentes: en PostgreSQL NOT (json->>'x' = ...) elimina filas con NULL
        # y el cupo quedaba siempre en 0 aunque la consulta sí se ejecutara.
        return (
            IaConsultaAuditoria.objects.using(db_alias)
            .filter(
                created_at__gte=inicio_mes,
                action_type__in=ejecutables,
                error_message="",
                metadata__counts_for_quota=True,
            )
            .count()
        )

    @classmethod
    def obtener_estado(cls, *, user: AbstractUser) -> IaQuotaStatus:
        admin_cfg = IaAdminConfigService.obtener_config(user)
        consumo = cls.consumo_mes_actual(user=user)
        limite = admin_cfg.limite_mensual
        if limite is None:
            raw = getattr(settings, "IA_LIMITE_MENSUAL_DEFAULT", None)
            if raw is not None:
                try:
                    limite = int(raw)
                except (TypeError, ValueError):
                    limite = None

        bloqueado = False
        mensaje = ""
        # Fallback del admin/API no habilita IA: solo fuentes confiables.
        if not admin_cfg.activo:
            bloqueado = True
            mensaje = _MENSAJE_PLAN_INACTIVO
        elif admin_cfg.vigencia_vencida:
            bloqueado = True
            mensaje = _MENSAJE_VIGENCIA_VENCIDA
        elif limite is not None and consumo >= limite:
            bloqueado = True
            mensaje = _MENSAJE_CUPO_AGOTADO

        disponibles = max(limite - consumo, 0) if limite is not None else None

        return IaQuotaStatus(
            habilitado=bool(admin_cfg.activo) and not admin_cfg.vigencia_vencida,
            limite_mensual=limite,
            consumo_periodo=consumo,
            disponibles=disponibles,
            bloqueado=bloqueado,
            mensaje=mensaje,
            vigencia_hasta=(
                admin_cfg.vigencia_hasta.isoformat()
                if admin_cfg.vigencia_hasta
                else None
            ),
            fuente_limite=admin_cfg.fuente,
        )

    @classmethod
    def assert_cupo_disponible(cls, user: AbstractUser) -> IaQuotaStatus:
        estado = cls.obtener_estado(user=user)
        if not estado.bloqueado:
            return estado
        if not estado.habilitado and estado.mensaje == _MENSAJE_PLAN_INACTIVO:
            raise IaFuncionalidadNoHabilitadaError()
        if estado.mensaje == _MENSAJE_VIGENCIA_VENCIDA:
            raise IaVigenciaVencidaError()
        raise IaCupoAgotadoError()
