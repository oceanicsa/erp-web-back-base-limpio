"""
Ejecutar conexiones con programación habilitada (todas las empresas).
"""

from __future__ import annotations

import logging
import uuid

from django.db import connections, transaction

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.integraciones.models.conexion import (
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.ejecucion import ModoEjecucionIntegracion
from ewoa.integraciones.services.conexion_envio_service import (
    IntegracionConexionEnvioService,
)
from ewoa.integraciones.services.conexion_programacion_service import (
    debe_ejecutar_programada,
    marcar_programacion_ejecutada,
)
from ewoa.integraciones.services.conexion_pull_service import (
    IntegracionConexionPullService,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa

logger = logging.getLogger(__name__)


def _advisory_lock_id_integracion(conexion_uuid: uuid.UUID) -> int:
    """
    Bigint estable a partir del UUID (mitades XOR); encaja en int63 positivo.
    """
    n = conexion_uuid.int
    mix = (n >> 64) ^ (n & 0xFFFFFFFFFFFFFFFF)
    lid = mix & 0x7FFFFFFFFFFFFFFF
    return lid if lid != 0 else 1


def _pg_try_lock_programacion(db_alias: str, conexion_uuid: uuid.UUID) -> bool:
    lock_id = _advisory_lock_id_integracion(conexion_uuid)
    with connections[db_alias].cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [lock_id])
        return bool(cursor.fetchone()[0])


def _pg_unlock_programacion(db_alias: str, conexion_uuid: uuid.UUID) -> None:
    lock_id = _advisory_lock_id_integracion(conexion_uuid)
    with connections[db_alias].cursor() as cursor:
        cursor.execute("SELECT pg_advisory_unlock(%s)", [lock_id])


def ejecutar_conexiones_programadas_pendientes(
    *,
    empresa_id: int | None = None,
) -> dict[str, int]:
    """Recorre tenants (índice catálogo) y lanza pull/envío en la franja horaria.

    Pensado para invocarse como mucho **una vez por hora** de reloj.
    """
    stats = {"empresas": 0, "evaluadas": 0, "ejecutadas": 0, "errores": 0}
    empresas = SuscriptorEmpresa.objects.using("default").filter(
        activo=True,
        integraciones_conexiones_programadas_activo=True,
    )
    if empresa_id is not None:
        empresas = empresas.filter(pk=empresa_id)
    for empresa in empresas.only("id").iterator():
        stats["empresas"] += 1
        try:
            db_alias = alias_bd_empresa(empresa.id)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning(
                "Programación integraciones: empresa %s: %s", empresa.id, exc
            )
            stats["errores"] += 1
            continue
        qs = IntegracionConexion.objects.using(db_alias).filter(
            activo=True,
            programacion_habilitada=True,
        )
        for conexion in qs.iterator():
            stats["evaluadas"] += 1
            conexion_pk = conexion.pk
            uid_conexion = uuid.UUID(str(conexion_pk))
            try:
                if not _pg_try_lock_programacion(db_alias, uid_conexion):
                    continue
                try:
                    with transaction.atomic(using=db_alias):
                        locked = (
                            IntegracionConexion.objects.using(db_alias)
                            .select_for_update()
                            .filter(pk=conexion_pk)
                            .first()
                        )
                        if locked is None or not debe_ejecutar_programada(locked):
                            continue
                    _ejecutar_conexion(empresa_id=empresa.id, conexion=locked)
                    marcar_programacion_ejecutada(locked, db_alias=db_alias)
                    stats["ejecutadas"] += 1
                finally:
                    _pg_unlock_programacion(db_alias, uid_conexion)
            except Exception as exc:  # pylint: disable=broad-except
                logger.exception(
                    "Programación integraciones falló empresa=%s conexion=%s: %s",
                    empresa.id,
                    conexion_pk,
                    exc,
                )
                stats["errores"] += 1
    return stats


def _ejecutar_conexion(*, empresa_id: int, conexion: IntegracionConexion) -> None:
    cid = uuid.UUID(str(conexion.id))
    kwargs = {
        "empresa_id": empresa_id,
        "conexion_id": cid,
        "usuario_id": None,
        "modo_ejecucion": ModoEjecucionIntegracion.PROGRAMADO,
    }
    if (
        conexion.modo == ModoIntegracionConexion.ENTRADA
        and conexion.metodo == MetodoIntegracionConexion.PULL
    ):
        IntegracionConexionPullService.ejecutar(**kwargs)
        return
    if (
        conexion.modo == ModoIntegracionConexion.SALIDA
        and conexion.metodo == MetodoIntegracionConexion.API
    ):
        IntegracionConexionEnvioService.ejecutar(**kwargs)
        return
    raise ValueError(f"Conexión {conexion.id} no admite programación automática")
