"""
Cupo de envíos de correo con PDF de documentos (límite admin, consumo tenant).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from django.db import connections
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.common.models.envio_correo_documento import EnvioCorreoDocumento
from ewoa.core.services.admin_api_client import get_empresa_correo_documento_cupo
from ewoa.core.services.admin_db_service import AdminDbService
from ewoa.core.services.plan_admin_service import _get_admin_connection_name
from ewoa.inventory.errors.errores_documento import DocumentoEnvioCorreoError

logger = logging.getLogger(__name__)


@dataclass
class CupoCorreoDocumento:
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


def contar_envios_correo_documento_periodo(using_db: Optional[str] = None) -> int:
    inicio = _inicio_mes()
    qs = EnvioCorreoDocumento.objects.filter(exito=True, created_at__gte=inicio)
    if using_db:
        qs = qs.using(using_db)
    total = 0
    for row in qs.values_list("cantidad_destinatarios", flat=True):
        total += int(row or 0)
    return total


def _cupo_desde_payload(data: dict) -> CupoCorreoDocumento:
    limite = data.get("correo_limite_envios_mensual")
    if limite is not None:
        try:
            limite = int(limite)
        except (TypeError, ValueError):
            limite = None

    consumo_raw = data.get("consumo_periodo")
    consumo = int(consumo_raw) if consumo_raw is not None else 0

    puede_enviar_raw = data.get("puede_enviar")
    if puede_enviar_raw is not None:
        puede_enviar = bool(puede_enviar_raw)
    else:
        puede_enviar = True
        if limite is not None:
            puede_enviar = consumo < limite

    disponibles = data.get("disponibles")
    if disponibles is not None:
        try:
            disponibles = int(disponibles)
        except (TypeError, ValueError):
            disponibles = None
    elif limite is not None:
        disponibles = max(0, limite - consumo)

    return CupoCorreoDocumento(
        limite=limite,
        consumo=consumo,
        disponibles=disponibles,
        puede_enviar=puede_enviar,
        consumo_fuente=str(data.get("consumo_fuente") or "admin_api"),
        consumo_error=str(data.get("consumo_error") or ""),
    )


def _cupo_desde_limites(
    limite: Optional[int],
    consumo: int,
    consumo_fuente: str,
    consumo_error: str = "",
) -> CupoCorreoDocumento:
    puede_enviar = True
    disponibles = None
    if limite is not None:
        disponibles = max(0, limite - consumo)
        puede_enviar = consumo < limite
    return CupoCorreoDocumento(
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
) -> Optional[CupoCorreoDocumento]:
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
                SELECT correo_limite_envios_mensual
                FROM core_suscriptorempresa
                WHERE id = %s
                """,
                [empresa_id],
            )
            row = cursor.fetchone()
            if not row:
                return None
            limite_empresa = row[0]
            if limite_empresa is not None:
                limite_int = int(limite_empresa)
            else:
                cursor.execute(
                    """
                    SELECT valor_numero
                    FROM core_configuraciongeneral
                    WHERE configuracion = %s
                    """,
                    ["correo_documento_limite_envios_mensual_default"],
                )
                cfg = cursor.fetchone()
                if cfg and cfg[0] is not None:
                    limite_int = int(cfg[0])
                else:
                    limite_int = 5000
            if limite_int < 0:
                limite_int = 0
    except Exception as exc:
        logger.debug("Cupo correo documento admin DB: %s", exc)
        return None

    consumo = contar_envios_correo_documento_periodo(using_db=using_db)
    return _cupo_desde_limites(
        limite=limite_int,
        consumo=consumo,
        consumo_fuente="admin_db",
    )


def obtener_cupo_correo_documento(
    empresa_id: int,
    using_db: Optional[str] = None,
) -> CupoCorreoDocumento:
    if empresa_id:
        data = get_empresa_correo_documento_cupo(empresa_id)
        if data:
            consumo_local = contar_envios_correo_documento_periodo(using_db=using_db)
            if data.get("consumo_periodo") is None:
                data = {**data, "consumo_periodo": consumo_local}
            return _cupo_desde_payload(data)

        cupo_db = _leer_desde_admin_db(empresa_id, using_db=using_db)
        if cupo_db is not None:
            return cupo_db

    consumo = contar_envios_correo_documento_periodo(using_db=using_db)
    return _cupo_desde_limites(
        limite=5000,
        consumo=consumo,
        consumo_fuente="fallback_global",
    )


def validar_cupo_antes_envio_correo_documento(
    *,
    empresa_id: int,
    using_db: Optional[str],
    cantidad_destinatarios: int,
) -> None:
    cupo = obtener_cupo_correo_documento(empresa_id, using_db=using_db)
    if cupo.limite is None:
        return
    if cupo.consumo_error and cupo.consumo_fuente == "unavailable":
        raise DocumentoEnvioCorreoError(
            mensaje=_("No se pudo verificar el cupo de envíos por correo."),
            solucion=_("Intente más tarde o contacte al administrador."),
        )
    proyectado = cupo.consumo + max(1, cantidad_destinatarios)
    if proyectado > cupo.limite:
        raise DocumentoEnvioCorreoError(
            mensaje=_("Se alcanzó el límite mensual de envíos por correo."),
            solucion=_(
                "Espere al siguiente mes o solicite al administrador "
                "aumentar el cupo de envíos."
            ),
        )


def registrar_envio_correo_documento_exitoso(
    *,
    origen: str,
    referencia_id: int,
    cantidad_destinatarios: int,
    using_db: Optional[str] = None,
) -> None:
    EnvioCorreoDocumento.objects.using(using_db).create(
        origen=origen,
        referencia_id=referencia_id,
        cantidad_destinatarios=max(1, cantidad_destinatarios),
        exito=True,
    )
