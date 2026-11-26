"""
Programación horaria e intervalo en días.
"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    EstadoIntegracionConexion,
    FrecuenciaProgramacionConexion,
    IntegracionConexion,
)
from ewoa.integraciones.services.conexion_programacion_service import (
    MIN_PROGRAMACION_CADA_DIAS,
    debe_ejecutar_programada,
    validar_programacion,
)

pytestmark = pytest.mark.django_db


def test_validar_programacion_requiere_hora():
    with pytest.raises(IntegracionNegocioError):
        validar_programacion(habilitada=True, hora=None, cada_dias=1)


def test_validar_programacion_minimo_un_dia():
    with pytest.raises(IntegracionNegocioError):
        validar_programacion(habilitada=True, hora=time(8, 0), cada_dias=0)


def test_validar_programacion_hora_en_punto():
    with pytest.raises(IntegracionNegocioError):
        validar_programacion(habilitada=True, hora=time(8, 30), cada_dias=7)


def test_debe_ejecutar_franja_horaria():
    conexion = IntegracionConexion(
        programacion_habilitada=True,
        programacion_hora=time(8, 0),
        programacion_cada_dias=1,
        programacion_ultima_ejecucion=None,
        estado=EstadoIntegracionConexion.ACTIVA,
        activo=True,
    )
    tz = ZoneInfo("America/Bogota")
    assert debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 10, 30, 8, 15, tzinfo=tz),
    )
    assert not debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 10, 30, 9, 0, tzinfo=tz),
    )


def test_debe_ejecutar_cada_dos_dias():
    conexion = IntegracionConexion(
        programacion_habilitada=True,
        programacion_hora=time(9, 0),
        programacion_frecuencia=FrecuenciaProgramacionConexion.INTERVALO,
        programacion_cada_dias=2,
        programacion_ultima_ejecucion=date(2026, 10, 28),
        estado=EstadoIntegracionConexion.ACTIVA,
        activo=True,
    )
    tz = ZoneInfo("America/Bogota")
    assert debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 10, 30, 9, 0, tzinfo=tz),
    )
    assert not debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 10, 29, 9, 0, tzinfo=tz),
    )


def test_minimo_intervalo_constante():
    assert MIN_PROGRAMACION_CADA_DIAS == 1


def test_debe_ejecutar_respeta_dia_semana():
    conexion = IntegracionConexion(
        programacion_habilitada=True,
        programacion_hora=time(8, 0),
        programacion_cada_dias=1,
        programacion_dias_semana=[1, 2, 3, 4, 5],
        programacion_ultima_ejecucion=None,
        estado=EstadoIntegracionConexion.ACTIVA,
        activo=True,
    )
    tz = ZoneInfo("America/Bogota")
    # 2026-11-01 domingo
    assert not debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 11, 1, 8, 0, tzinfo=tz),
    )
    # 2026-11-02 lunes
    assert debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 11, 2, 8, 0, tzinfo=tz),
    )
