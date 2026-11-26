"""
Utilidades para el manejo de períodos
"""

from typing import Optional

from django.db.models import Q

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.models.periodo import Periodo


class PeriodoNoExisteError(Exception):
    """Excepción cuando un período no existe"""

    def __init__(self, anio: int, mes: int):
        self.anio = anio
        self.mes = mes
        super().__init__(f"El período {anio}-{mes:02d} no existe")


def obtener_periodo(anio: int, mes: int) -> Optional[Periodo]:
    """
    Obtener un período por año y mes.

    Returns:
        Periodo si existe
        None si no existe
    """
    try:
        return Periodo.objects.get(anio=anio, mes=mes)
    except Periodo.DoesNotExist:
        return None


def periodo_esta_cerrado(anio: int, mes: int) -> bool:
    """
    Verificar si un período está cerrado.

    Returns:
        True si el período está cerrado o no existe
        False si el período está abierto
    """
    periodo = obtener_periodo(anio, mes)
    if periodo is None:
        return True
    return periodo.esta_cerrado()


def periodo_esta_abierto(anio: int, mes: int) -> bool:
    """
    Verificar si un período está abierto.

    Returns:
        True si el período está abierto
        False si el período está cerrado o no existe
    """
    periodo = obtener_periodo(anio, mes)
    return periodo is not None and periodo.esta_abierto()


def periodo_existe_y_esta_abierto(anio: int, mes: int) -> None:
    """
    Valida que el período exista y esté abierto.

    A diferencia de periodo_esta_abierto (bool), distingue el motivo del fallo
    y lanza PeriodoNotFoundError (PER_003) o PeriodoClosedError (PER_007).
    """
    periodo = obtener_periodo(anio, mes)
    if periodo is None:
        raise PeriodoNotFoundError()
    if not periodo.esta_abierto():
        raise PeriodoClosedError()


def filtro_rango_periodos(
    anio_inicial: int,
    mes_inicial: int,
    anio_final: int,
    mes_final: int,
    *,
    campo_anio: str = "anio",
    campo_mes: str = "mes",
) -> Q:
    """
    Filtro inclusivo por rango calendario (año, mes).

    Incluye periodos desde (anio_inicial, mes_inicial) hasta
    (anio_final, mes_final), comparando primero por año y luego por mes.
    """
    return (
        Q(**{f"{campo_anio}__gt": anio_inicial})
        | Q(**{f"{campo_anio}": anio_inicial, f"{campo_mes}__gte": mes_inicial})
    ) & (
        Q(**{f"{campo_anio}__lt": anio_final})
        | Q(**{f"{campo_anio}": anio_final, f"{campo_mes}__lte": mes_final})
    )
