"""
Utilidades para calcular días hábiles según normativa colombiana.
Excluye fines de semana (sábado y domingo) y días festivos.
"""

from datetime import date, datetime, timedelta
from typing import List, Optional

from django.conf import settings
from django.utils import timezone

# Festivos fijos en Colombia (mes-día)
FESTIVOS_FIJOS_COLOMBIA = [
    (1, 1),  # Año Nuevo
    (5, 1),  # Día del Trabajo
    (7, 20),  # Día de la Independencia
    (8, 7),  # Batalla de Boyacá
    (12, 8),  # Inmaculada Concepción
    (12, 25),  # Navidad
]

# Festivos que dependen del año (ej: Semana Santa, etc.)
# Estos se calculan dinámicamente o se pueden agregar a configuración


def es_dia_habil(
    fecha: date, festivos_adicionales: Optional[List[date]] = None
) -> bool:
    """
    Verifica si una fecha es día hábil (no es fin de semana ni festivo).

    Args:
        fecha: Fecha a verificar
        festivos_adicionales: Lista opcional de fechas festivas adicionales

    Returns:
        True si es día hábil, False en caso contrario
    """
    # Verificar si es fin de semana (sábado=5, domingo=6)
    if fecha.weekday() >= 5:
        return False

    # Verificar festivos fijos
    if (fecha.month, fecha.day) in FESTIVOS_FIJOS_COLOMBIA:
        return False

    # Verificar festivos adicionales
    if festivos_adicionales:
        if fecha in festivos_adicionales:
            return False

    # Verificar festivos configurables desde settings (opcional)
    festivos_config = getattr(settings, "FESTIVOS_COLOMBIA", [])
    if isinstance(festivos_config, list):
        for festivo in festivos_config:
            if isinstance(festivo, (date, datetime)):
                festivo_date = (
                    festivo.date() if isinstance(festivo, datetime) else festivo
                )
                if fecha == festivo_date:
                    return False

    return True


def calcular_dias_habiles(
    fecha_inicio: date,
    fecha_fin: date,
    festivos_adicionales: Optional[List[date]] = None,
) -> int:
    """
    Calcula el número de días hábiles entre dos fechas (inclusive).

    Args:
        fecha_inicio: Fecha de inicio
        fecha_fin: Fecha de fin
        festivos_adicionales: Lista opcional de fechas festivas adicionales

    Returns:
        Número de días hábiles entre las fechas
    """
    if fecha_inicio > fecha_fin:
        return 0

    dias_habiles = 0
    fecha_actual = fecha_inicio

    while fecha_actual <= fecha_fin:
        if es_dia_habil(fecha_actual, festivos_adicionales):
            dias_habiles += 1
        fecha_actual += timedelta(days=1)

    return dias_habiles


def fecha_mas_dias_habiles(
    fecha_inicio: date, dias: int, festivos_adicionales: Optional[List[date]] = None
) -> date:
    """
    Calcula la fecha resultante de sumar N días hábiles a una fecha inicial.

    Args:
        fecha_inicio: Fecha inicial
        dias: Número de días hábiles a sumar
        festivos_adicionales: Lista opcional de fechas festivas adicionales

    Returns:
        Fecha resultante después de sumar los días hábiles
    """
    if dias <= 0:
        return fecha_inicio

    fecha_actual = fecha_inicio
    dias_agregados = 0

    while dias_agregados < dias:
        fecha_actual += timedelta(days=1)
        if es_dia_habil(fecha_actual, festivos_adicionales):
            dias_agregados += 1

    return fecha_actual


def dias_habiles_desde(
    fecha_inicio: date, festivos_adicionales: Optional[List[date]] = None
) -> int:
    """
    Calcula los días hábiles transcurridos desde una fecha hasta hoy.

    Args:
        fecha_inicio: Fecha inicial
        festivos_adicionales: Lista opcional de fechas festivas adicionales

    Returns:
        Número de días hábiles transcurridos
    """
    fecha_hoy = timezone.now().date()
    return calcular_dias_habiles(fecha_inicio, fecha_hoy, festivos_adicionales)
