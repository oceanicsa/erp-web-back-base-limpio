"""Cupo Consultas DIAN: límite en admin (SuscriptorEmpresa), consumo en BD tenant."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import connections
from django.utils import timezone

from ewoa.contabilidad.errors.errores_consultas_dian import (
    MENSAJE_CUPO_AGOTADO,
    ConsultasDianCupoAgotadoError,
    ConsultasDianModuloNoHabilitadoError,
    mensaje_renovacion_pendiente,
)
from ewoa.contabilidad.models.consultas_dian_auditoria import ConsultasDianAuditoria
from ewoa.core.services.admin_api_client import get_empresa_consultas_dian_cupo
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name

logger = logging.getLogger(__name__)


@dataclass
class ConsultasDianQuotaStatus:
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


def _proxima_renovacion_calendario(ref: Optional[date] = None) -> date:
    hoy = ref or timezone.localdate()
    if hoy.month == 12:
        return date(hoy.year + 1, 1, 1)
    return date(hoy.year, hoy.month + 1, 1)


def _resolver_limite_default() -> Optional[int]:
    raw = getattr(settings, "DIAN_LIMITE_MENSUAL_DEFAULT", None)
    if raw is None:
        return None
    try:
        limite = int(raw)
    except (TypeError, ValueError):
        return None
    return limite if limite > 0 else None


def _cupo_desde_limites(
    *,
    activo: bool,
    limite: Optional[int],
    consumo: int,
    fuente: str,
) -> ConsultasDianQuotaStatus:
    inicio = _inicio_mes_calendario()
    proxima = _proxima_renovacion_calendario()
    disponibles = max(0, limite - consumo) if limite is not None else None
    bloqueado_por_limite = limite is not None and consumo >= limite
    bloqueado = (not activo) or bloqueado_por_limite
    mensaje = ""
    if not activo:
        mensaje = (
            "Las Consultas DIAN no están habilitadas en su plan. "
            "Contacte a su asesor comercial para activarlas."
        )
    elif bloqueado_por_limite:
        mensaje = MENSAJE_CUPO_AGOTADO
    return ConsultasDianQuotaStatus(
        habilitado=activo,
        limite_mensual=limite,
        consumo_periodo=consumo,
        disponibles=disponibles,
        bloqueado=bloqueado,
        mensaje=mensaje,
        consumo_periodo_inicio=inicio.isoformat(),
        proxima_renovacion=proxima.isoformat(),
        fuente_limite=fuente,
    )


def _cupo_desde_admin_payload(data: Dict[str, Any]) -> ConsultasDianQuotaStatus:
    limite = data.get("dian_limite_consultas_mensual")
    if limite is not None:
        try:
            limite = int(limite)
        except (TypeError, ValueError):
            limite = None
        if limite is not None and limite <= 0:
            limite = None

    consumo_raw = data.get("consumo_periodo")
    consumo = int(consumo_raw) if consumo_raw is not None else 0
    activo = bool(data.get("dian_consultas_activo", True))
    fuente = str(data.get("consumo_fuente") or "admin_api")

    if limite is None:
        limite = _resolver_limite_default()
        fuente_limite = "fallback_default"
    else:
        fuente_limite = fuente

    estado = _cupo_desde_limites(
        activo=activo,
        limite=limite,
        consumo=consumo,
        fuente=fuente_limite,
    )
    proxima_raw = data.get("proxima_renovacion")
    if proxima_raw:
        estado.proxima_renovacion = str(proxima_raw)[:10]
    inicio_raw = data.get("consumo_periodo_inicio")
    if inicio_raw:
        estado.consumo_periodo_inicio = str(inicio_raw)[:10]
    return estado


class ConsultasDianQuotaService:
    @staticmethod
    def _empresa_id_from_user(user: AbstractUser) -> Optional[int]:
        return getattr(user, "empresa_id", None)

    @classmethod
    def consumo_mes_actual(cls) -> int:
        return ConsultasDianAuditoria.consumo_mes_actual()

    @classmethod
    def _leer_desde_admin_db(
        cls, empresa_id: int
    ) -> Optional[ConsultasDianQuotaStatus]:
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
                    SELECT dian_consultas_activo, dian_limite_consultas_mensual
                    FROM core_suscriptorempresa
                    WHERE id = %s
                    """,
                    [empresa_id],
                )
                row = cursor.fetchone()
        except Exception as exc:
            logger.debug("Cupo DIAN admin DB no disponible (¿migración 0044?): %s", exc)
            return None

        if not row:
            return None

        activo, limite_raw = row
        limite = (
            int(limite_raw) if limite_raw is not None else _resolver_limite_default()
        )
        if limite is not None and limite <= 0:
            limite = None
        consumo = cls.consumo_mes_actual()
        return _cupo_desde_limites(
            activo=bool(activo),
            limite=limite,
            consumo=consumo,
            fuente="admin_db",
        )

    @classmethod
    def obtener_estado(cls, *, user: AbstractUser) -> ConsultasDianQuotaStatus:
        empresa_id = cls._empresa_id_from_user(user)
        if not empresa_id:
            return _cupo_desde_limites(
                activo=False,
                limite=_resolver_limite_default(),
                consumo=0,
                fuente="sin_empresa",
            )

        cupo_db = cls._leer_desde_admin_db(empresa_id)
        if cupo_db is not None:
            return cupo_db

        data = get_empresa_consultas_dian_cupo(empresa_id)
        if data:
            if data.get("consumo_fuente") == "unavailable":
                data = {**data, "consumo_periodo": cls.consumo_mes_actual()}
            return _cupo_desde_admin_payload(data)

        consumo = cls.consumo_mes_actual()
        return _cupo_desde_limites(
            activo=False,
            limite=_resolver_limite_default(),
            consumo=consumo,
            fuente="admin_no_disponible",
        )

    @classmethod
    def assert_cupo_disponible(cls, user: AbstractUser) -> ConsultasDianQuotaStatus:
        estado = cls.obtener_estado(user=user)
        if estado.bloqueado:
            if not estado.habilitado:
                raise ConsultasDianModuloNoHabilitadoError()
            proxima = None
            try:
                from datetime import date

                proxima = date.fromisoformat(estado.proxima_renovacion[:10])
            except (TypeError, ValueError):
                proxima = None
            raise ConsultasDianCupoAgotadoError(proxima_renovacion=proxima)
        return estado

    @classmethod
    def registrar_auditoria(
        cls,
        user: AbstractUser,
        tipo_consulta: str,
        *,
        exito: bool,
        tiempo_respuesta_ms: int | None = None,
    ) -> None:
        ConsultasDianAuditoria.registrar(
            tipo_consulta=tipo_consulta,
            usuario_id=getattr(user, "id", None),
            empresa_id=cls._empresa_id_from_user(user),
            exito=exito,
            tiempo_respuesta_ms=tiempo_respuesta_ms,
        )

    @staticmethod
    def registrar_consumo(
        user: AbstractUser,
        tipo_consulta: str,
        *,
        tiempo_respuesta_ms: int | None = None,
    ) -> None:
        ConsultasDianQuotaService.registrar_auditoria(
            user,
            tipo_consulta,
            exito=True,
            tiempo_respuesta_ms=tiempo_respuesta_ms,
        )

    @staticmethod
    def estado_a_dict(estado: ConsultasDianQuotaStatus) -> dict:
        return {
            "habilitado": estado.habilitado,
            "limite_mensual": estado.limite_mensual,
            "consumo_periodo": estado.consumo_periodo,
            "disponibles": estado.disponibles,
            "bloqueado": estado.bloqueado,
            "mensaje": estado.mensaje,
            "consumo_periodo_inicio": estado.consumo_periodo_inicio,
            "proxima_renovacion": estado.proxima_renovacion,
            "fuente_limite": estado.fuente_limite,
        }
