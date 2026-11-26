"""Funciones puras de mora de suscripción (alineadas con admin)."""

from datetime import date

from ewoa.core.services.empresa_renovacion_mora import (
    calcular_dias_en_mora,
    calcular_mostrar_aviso_mora,
)


def test_calcular_dias_en_mora():
    hoy = date(2026, 11, 18)
    assert calcular_dias_en_mora(date(2026, 11, 17), hoy) == 1
    assert calcular_dias_en_mora(date(2026, 11, 18), hoy) == 0
    assert calcular_dias_en_mora(None, hoy) == 0


def test_mostrar_aviso_expirado_vencido():
    hoy = date(2026, 11, 18)
    assert (
        calcular_mostrar_aviso_mora(
            es_plan_prueba=False,
            tiene_vigente=False,
            estado_renovacion=2,
            fecha_expiracion=date(2026, 11, 17),
            hoy=hoy,
        )
        is True
    )


def test_mostrar_aviso_no_si_hay_vigente():
    hoy = date(2026, 11, 18)
    assert (
        calcular_mostrar_aviso_mora(
            es_plan_prueba=False,
            tiene_vigente=True,
            estado_renovacion=1,
            fecha_expiracion=date(2026, 11, 17),
            hoy=hoy,
        )
        is False
    )