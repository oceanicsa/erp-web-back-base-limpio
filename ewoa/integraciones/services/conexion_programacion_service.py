"""
Cuándo ejecutar una conexión según hora e intervalo en días.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    EstadoIntegracionConexion,
    FrecuenciaProgramacionConexion,
    IntegracionConexion,
    dias_semana_programacion_defecto,
)

MIN_PROGRAMACION_CADA_DIAS = 1
MAX_PROGRAMACION_CADA_DIAS = 365


def _zona_horaria_conexion(conexion: IntegracionConexion) -> ZoneInfo:
    raw = (conexion.programacion_zona_horaria or "").strip() or "America/Bogota"
    try:
        return ZoneInfo(raw)
    except (ValueError, KeyError):
        return ZoneInfo("America/Bogota")


def _ahora_en_zona_conexion(
    conexion: IntegracionConexion,
    ahora: datetime | None,
) -> datetime:
    base = ahora or timezone.now()
    if timezone.is_naive(base):
        base = timezone.make_aware(base, timezone.get_current_timezone())
    return base.astimezone(_zona_horaria_conexion(conexion))


def _intervalo_dias_conexion(conexion: IntegracionConexion) -> int:
    freq = conexion.programacion_frecuencia or FrecuenciaProgramacionConexion.DIARIO
    if freq == FrecuenciaProgramacionConexion.SEMANAL:
        return 7
    if freq == FrecuenciaProgramacionConexion.DIARIO:
        return 1
    return max(
        MIN_PROGRAMACION_CADA_DIAS,
        int(conexion.programacion_cada_dias or 1),
    )


def _dow_ui_a_python(dia_ui: int) -> int:
    """
    UI: 0=domingo; Python weekday: 0=lunes … 6=domingo.
    """
    if dia_ui == 0:
        return 6
    return int(dia_ui) - 1


def _dia_semana_permitido(conexion: IntegracionConexion, cuando: datetime) -> bool:
    raw = conexion.programacion_dias_semana
    if not raw:
        raw = dias_semana_programacion_defecto()
    if not isinstance(raw, list) or not raw:
        return True
    permitidos = {_dow_ui_a_python(int(d)) for d in raw if isinstance(d, int)}
    if not permitidos:
        return True
    return cuando.weekday() in permitidos


def validar_programacion(
    *,
    habilitada: bool,
    hora: time | None,
    cada_dias: int | None,
    frecuencia: str | None = None,
    dias_semana: list[Any] | None = None,
) -> None:
    if not habilitada:
        return
    if hora is None:
        raise IntegracionNegocioError(
            "Falta programacion_hora cuando la programación está habilitada",
            code="INTEGRACION_CONEXION",
        )
    if hora.minute != 0 or hora.second != 0:
        raise IntegracionNegocioError(
            "programacion_hora debe ser en punto (HH:00:00)",
            code="INTEGRACION_CONEXION",
        )
    dias = MIN_PROGRAMACION_CADA_DIAS if cada_dias is None else int(cada_dias)
    if dias < MIN_PROGRAMACION_CADA_DIAS or dias > MAX_PROGRAMACION_CADA_DIAS:
        raise IntegracionNegocioError(
            f"programacion_cada_dias debe estar entre "
            f"{MIN_PROGRAMACION_CADA_DIAS} y {MAX_PROGRAMACION_CADA_DIAS}",
            code="INTEGRACION_CONEXION",
        )
    if frecuencia == FrecuenciaProgramacionConexion.SEMANAL and dias != 7:
        raise IntegracionNegocioError(
            "programacion_cada_dias debe ser 7 cuando la frecuencia es semanal",
            code="INTEGRACION_CONEXION",
        )
    if frecuencia == FrecuenciaProgramacionConexion.DIARIO and dias != 1:
        raise IntegracionNegocioError(
            "programacion_cada_dias debe ser 1 cuando la frecuencia es diaria",
            code="INTEGRACION_CONEXION",
        )
    if dias_semana is not None:
        if not isinstance(dias_semana, list) or not dias_semana:
            raise IntegracionNegocioError(
                "programacion_dias_semana debe ser una lista no vacía",
                code="INTEGRACION_CONEXION",
            )
        for dia in dias_semana:
            if not isinstance(dia, int) or dia < 0 or dia > 6:
                raise IntegracionNegocioError(
                    "programacion_dias_semana usa enteros 0 (dom) a 6 (sáb)",
                    code="INTEGRACION_CONEXION",
                )


def debe_ejecutar_programada(  # pylint: disable=too-many-return-statements
    conexion: IntegracionConexion,
    *,
    ahora: datetime | None = None,
) -> bool:
    if not conexion.programacion_habilitada:
        return False
    if not conexion.activo:
        return False
    if conexion.estado != EstadoIntegracionConexion.ACTIVA:
        return False
    hora_prog = conexion.programacion_hora
    if hora_prog is None:
        return False
    now = _ahora_en_zona_conexion(conexion, ahora)
    if now.hour != hora_prog.hour:
        return False
    if not _dia_semana_permitido(conexion, now):
        return False
    ultima = conexion.programacion_ultima_ejecucion
    if ultima is None:
        return True
    intervalo = _intervalo_dias_conexion(conexion)
    return (now.date() - ultima).days >= intervalo


def marcar_programacion_ejecutada(
    conexion: IntegracionConexion,
    *,
    db_alias: str,
    cuando: date | None = None,
) -> None:
    conexion.programacion_ultima_ejecucion = (
        cuando or _ahora_en_zona_conexion(conexion, None).date()
    )
    conexion.save(
        using=db_alias,
        update_fields=["programacion_ultima_ejecucion"],
    )


def etiqueta_programacion_conexion(conexion: IntegracionConexion) -> str:
    hora = conexion.programacion_hora
    hh = hora.strftime("%H:%M") if hora else "--:--"
    freq = conexion.programacion_frecuencia or FrecuenciaProgramacionConexion.DIARIO
    if freq == FrecuenciaProgramacionConexion.DIARIO:
        return f"Diario {hh}"
    if freq == FrecuenciaProgramacionConexion.SEMANAL:
        return f"Semanal {hh}"
    dias = int(conexion.programacion_cada_dias or 1)
    return f"Cada {dias} días {hh}"
