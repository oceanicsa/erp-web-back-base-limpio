"""Cupo mensual análisis IA sobre informes (independiente de OceanicIA)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import connections, transaction
from django.utils import timezone

from ewoa.core.services.admin_api_client import get_empresa_informe_ia_cupo
from ewoa.core.tenant_transaction import resolve_ia_db_alias
from ewoa.ia.errors.errores_ia import (
    IaInformeIaCupoAgotadoError,
    IaInformeIaNoHabilitadoError,
)
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.ia.services.informe_ia_admin_config_service import InformeIaAdminConfigService

logger = logging.getLogger(__name__)

# Namespace advisory lock PostgreSQL (informe IA cupo por usuario).
_INFORME_IA_ADVISORY_LOCK_NS = 913_417

_MENSAJE_CUPO_AGOTADO = (
    "Ha alcanzado el límite de análisis IA sobre informes este mes. "
    "El cupo se renueva el primer día del mes siguiente."
)
_MENSAJE_NO_HABILITADO = (
    "El análisis IA sobre informes no está habilitado para su empresa. "
    "Contacte a su asesor comercial."
)


@dataclass
class InformeIaQuotaStatus:
    habilitado: bool
    limite_mensual: Optional[int]
    consumo_periodo: int
    disponibles: Optional[int]
    bloqueado: bool
    mensaje: str
    consumo_periodo_inicio: str
    proxima_renovacion: str
    fuente_limite: str = ""


def _inicio_mes_calendario(ref: Optional[date] = None) -> date:
    hoy = ref or timezone.localdate()
    return hoy.replace(day=1)


def _inicio_mes_local_aware() -> datetime:
    """Inicio del mes calendario local (alineado con renovación mostrada al usuario)."""
    primer_dia = timezone.localdate().replace(day=1)
    naive = datetime.combine(primer_dia, time.min)
    return timezone.make_aware(naive)


def _proxima_renovacion_calendario(ref: Optional[date] = None) -> date:
    hoy = ref or timezone.localdate()
    if hoy.month == 12:
        return date(hoy.year + 1, 1, 1)
    return date(hoy.year, hoy.month + 1, 1)


class InformeIaQuotaService:
    @staticmethod
    def _parse_int_opcional(valor) -> Optional[int]:
        if valor is None:
            return None
        try:
            return int(valor)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _limite_desde_settings() -> int:
        raw = getattr(settings, "INFORME_IA_LIMITE_MENSUAL_DEFAULT", None)
        try:
            return int(raw) if raw is not None else 10
        except (TypeError, ValueError):
            return 10

    @staticmethod
    def consumo_mes_actual(*, user: AbstractUser | None = None) -> int:
        inicio_mes = _inicio_mes_local_aware()
        db_alias = resolve_ia_db_alias(user)
        return (
            IaConsultaAuditoria.objects.using(db_alias)
            .filter(
                created_at__gte=inicio_mes,
                action_type=IaActionType.INFORME_ANALISIS,
                error_message="",
                metadata__counts_for_quota=True,
            )
            .count()
        )

    @classmethod
    def obtener_estado(cls, *, user: AbstractUser) -> InformeIaQuotaStatus:
        admin_cfg = InformeIaAdminConfigService.obtener_config(user)
        consumo = cls.consumo_mes_actual(user=user)
        limite = admin_cfg.limite_mensual
        if limite is None:
            raw = getattr(settings, "INFORME_IA_LIMITE_MENSUAL_DEFAULT", None)
            try:
                limite = int(raw) if raw is not None else 10
            except (TypeError, ValueError):
                limite = 10

        bloqueado = False
        mensaje = ""
        if not admin_cfg.activo:
            bloqueado = True
            mensaje = _MENSAJE_NO_HABILITADO
        elif limite is not None and consumo >= limite:
            bloqueado = True
            mensaje = _MENSAJE_CUPO_AGOTADO

        disponibles = max(limite - consumo, 0) if limite is not None else None
        inicio = _inicio_mes_calendario()
        proxima = _proxima_renovacion_calendario()

        return InformeIaQuotaStatus(
            habilitado=bool(admin_cfg.activo),
            limite_mensual=limite,
            consumo_periodo=consumo,
            disponibles=disponibles,
            bloqueado=bloqueado,
            mensaje=mensaje,
            consumo_periodo_inicio=inicio.isoformat(),
            proxima_renovacion=proxima.isoformat(),
            fuente_limite=admin_cfg.fuente,
        )

    @classmethod
    def assert_cupo_disponible(cls, user: AbstractUser) -> InformeIaQuotaStatus:
        estado = cls.obtener_estado(user=user)
        if not estado.bloqueado:
            return estado
        if not estado.habilitado:
            raise IaInformeIaNoHabilitadoError()
        raise IaInformeIaCupoAgotadoError()

    @classmethod
    def reservar_cupo_atomico(
        cls,
        user: AbstractUser,
        *,
        informe_codigo: str,
        informe_titulo: str,
    ) -> IaConsultaAuditoria:
        """Bloquea por usuario, valida cupo y registra consumo antes del HTTP al micro."""
        db_alias = resolve_ia_db_alias(user)
        with transaction.atomic(using=db_alias):
            with connections[db_alias].cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s, %s)",
                    [_INFORME_IA_ADVISORY_LOCK_NS, int(user.pk)],
                )
            cls.assert_cupo_disponible(user=user)
            return IaConsultaAuditoria.objects.using(db_alias).create(
                usuario=user,
                conversacion=None,
                canal=IaCanal.ERP,
                action_type=IaActionType.INFORME_ANALISIS,
                pregunta=f"Análisis IA: {informe_titulo}"[:4000],
                resultado_resumen="",
                metadata={"counts_for_quota": True, "informe_codigo": informe_codigo},
            )

    @staticmethod
    def liberar_reserva(user: AbstractUser, auditoria: IaConsultaAuditoria) -> None:
        db_alias = resolve_ia_db_alias(user)
        IaConsultaAuditoria.objects.using(db_alias).filter(pk=auditoria.pk).delete()

    @classmethod
    def obtener_estado_desde_admin_api(cls, *, user: AbstractUser) -> InformeIaQuotaStatus:
        """Preferir payload admin (consumo remoto) cuando la API responde."""
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            return cls.obtener_estado(user=user)

        data = get_empresa_informe_ia_cupo(int(empresa_id))
        if not data:
            return cls.obtener_estado(user=user)

        limite = cls._parse_int_opcional(data.get("informe_ia_limite_mensual"))
        if limite is None:
            limite = cls._limite_desde_settings()
        consumo = cls._parse_int_opcional(data.get("consumo_periodo")) or 0
        activo = bool(data.get("informe_ia_activo", False))
        bloqueado = bool(data.get("bloqueado", False))
        mensaje = ""
        if not activo:
            mensaje = _MENSAJE_NO_HABILITADO
        elif bloqueado:
            mensaje = _MENSAJE_CUPO_AGOTADO

        disponibles = cls._parse_int_opcional(data.get("disponibles"))
        if disponibles is None and limite is not None:
            disponibles = max(0, int(limite) - consumo)

        return InformeIaQuotaStatus(
            habilitado=activo,
            limite_mensual=limite,
            consumo_periodo=consumo,
            disponibles=disponibles,
            bloqueado=bloqueado,
            mensaje=mensaje,
            consumo_periodo_inicio=str(
                data.get("consumo_periodo_inicio")
                or _inicio_mes_calendario().isoformat()
            ),
            proxima_renovacion=str(
                data.get("proxima_renovacion")
                or _proxima_renovacion_calendario().isoformat()
            ),
            fuente_limite="admin_api",
        )
