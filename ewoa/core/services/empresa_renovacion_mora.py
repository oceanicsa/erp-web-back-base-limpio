"""
Resumen de mora de suscripción (mismas reglas que admin / dashboard_saas).
Lectura admin vía SQL en plan_admin_service; funciones puras reutilizables.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Optional

ESTADO_RENOVACION_ACTIVO = 1
ESTADO_RENOVACION_EXPIRADO = 2

ESTADOS_AVISO_MORA = (ESTADO_RENOVACION_ACTIVO, ESTADO_RENOVACION_EXPIRADO)


@dataclass(frozen=True)
class EmpresaMoraResumen:
    en_mora: bool
    dias_en_mora: int
    mostrar_aviso_mora: bool


def _coerce_date(value: Any) -> Optional[date]:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def calcular_dias_en_mora(
    fecha_expiracion: Optional[date], hoy: date
) -> int:
    if not fecha_expiracion or fecha_expiracion >= hoy:
        return 0
    return (hoy - fecha_expiracion).days


def calcular_mostrar_aviso_mora(
    *,
    es_plan_prueba: bool,
    tiene_vigente: bool,
    estado_renovacion: Optional[int],
    fecha_expiracion: Optional[date],
    hoy: date,
) -> bool:
    if es_plan_prueba or tiene_vigente:
        return False
    if estado_renovacion not in ESTADOS_AVISO_MORA:
        return False
    if not fecha_expiracion or fecha_expiracion >= hoy:
        return False
    return True


def _empresa_tiene_renovacion_vigente_cursor(cursor, empresa_id: int, hoy: date) -> bool:
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM core_empresarenovacionplan
            WHERE suscriptor_empresa_id = %s
              AND estado = %s
              AND fecha_suscripcion <= %s
              AND fecha_expiracion >= %s
        )
        """,
        [empresa_id, ESTADO_RENOVACION_ACTIVO, hoy, hoy],
    )
    row = cursor.fetchone()
    return bool(row and row[0])


def _empresa_en_mora_kpi_cursor(cursor, empresa_id: int, hoy: date) -> bool:
    if _empresa_tiene_renovacion_vigente_cursor(cursor, empresa_id, hoy):
        return False
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM core_empresarenovacionplan
            WHERE suscriptor_empresa_id = %s
              AND estado = %s
              AND fecha_expiracion < %s
        )
        """,
        [empresa_id, ESTADO_RENOVACION_ACTIVO, hoy],
    )
    row = cursor.fetchone()
    return bool(row and row[0])


def resumen_mora_empresa_desde_admin(
    cursor,
    empresa_id: int,
    *,
    estado_renovacion: Optional[int],
    fecha_expiracion: Any,
    es_plan_prueba: bool,
    hoy: Optional[date] = None,
) -> EmpresaMoraResumen:
    hoy = hoy or date.today()
    fecha = _coerce_date(fecha_expiracion)
    tiene_vigente = _empresa_tiene_renovacion_vigente_cursor(cursor, empresa_id, hoy)
    en_mora = _empresa_en_mora_kpi_cursor(cursor, empresa_id, hoy)
    dias = calcular_dias_en_mora(fecha, hoy)
    mostrar = calcular_mostrar_aviso_mora(
        es_plan_prueba=es_plan_prueba,
        tiene_vigente=tiene_vigente,
        estado_renovacion=estado_renovacion,
        fecha_expiracion=fecha,
        hoy=hoy,
    )
    return EmpresaMoraResumen(
        en_mora=en_mora,
        dias_en_mora=dias,
        mostrar_aviso_mora=mostrar,
    )