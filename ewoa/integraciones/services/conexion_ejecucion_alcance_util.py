"""
Alcance JSON inicial al crear una ejecución de conexión.
"""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    EstadoIntegracionConexion,
    IntegracionConexion,
)
from ewoa.integraciones.models.ejecucion import ModoEjecucionIntegracion
from ewoa.integraciones.services.conexion_programacion_service import (
    etiqueta_programacion_conexion,
)


def validar_estado_conexion_para_ejecucion(
    conexion: IntegracionConexion,
    *,
    modo_ejecucion: str,
) -> None:
    """Manual (prueba en UI): borrador o activa.

    Programado: solo activa.
    """
    estado = conexion.estado
    if modo_ejecucion == ModoEjecucionIntegracion.PROGRAMADO:
        if estado != EstadoIntegracionConexion.ACTIVA:
            raise IntegracionNegocioError(
                "La conexión no está en estado activa",
                code="INTEGRACION_CONEXION",
            )
        return
    if estado in (
        EstadoIntegracionConexion.ACTIVA,
        EstadoIntegracionConexion.BORRADOR,
    ):
        return
    raise IntegracionNegocioError(
        "La conexión no está en estado activa",
        code="INTEGRACION_CONEXION",
    )


def alcance_inicial_ejecucion(
    *,
    conexion: IntegracionConexion,
    modo_ejecucion: str,
) -> dict[str, Any]:
    alcance: dict[str, Any] = {}
    if modo_ejecucion == ModoEjecucionIntegracion.PROGRAMADO:
        alcance["programacion_resumen"] = etiqueta_programacion_conexion(conexion)
    return alcance


def persistir_cursor_incremental(
    conexion: IntegracionConexion,
    db_alias: str,
    *,
    cuando=None,
) -> None:
    """
    Unifica updated_since (envío) y ultima_ejecucion (plantillas pull).
    """
    instante = cuando or timezone.now()
    now_iso = instante.isoformat()
    conexion.cursor = {
        **(conexion.cursor or {}),
        "updated_since": now_iso,
        "ultima_ejecucion": now_iso,
    }
    conexion.save(using=db_alias, update_fields=["cursor"])
