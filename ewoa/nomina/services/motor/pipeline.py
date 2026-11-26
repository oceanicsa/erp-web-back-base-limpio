from __future__ import annotations

from ewoa.nomina.services.motor.contexto import ContextoLiquidacion
from ewoa.nomina.services.motor.etapas import (
    build_contexto,
    calcular_dias_netos,
    calcular_ibc,
    calcular_neto,
    causar_provisiones,
    costo_empleador,
    deducciones_novedades,
    deducciones_ss,
    devengos_base,
    devengos_novedades,
    persistir,
    retencion_fuente,
)


_ETAPAS = (
    calcular_dias_netos,
    devengos_base,
    devengos_novedades,
    calcular_ibc,
    deducciones_ss,
    costo_empleador,
    deducciones_novedades,
    retencion_fuente,
    calcular_neto,
    causar_provisiones,
)


class LiquidacionMotorV1:
    @classmethod
    def liquidar(cls, ctx: ContextoLiquidacion) -> ContextoLiquidacion:
        for etapa in (*_ETAPAS, persistir):
            ctx = etapa(ctx)
        return ctx

    @classmethod
    def simular(cls, ctx: ContextoLiquidacion) -> ContextoLiquidacion:
        """Mismas etapas, sin escribir el detalle ni las líneas."""
        for etapa in _ETAPAS:
            ctx = etapa(ctx)
        return ctx


def construir_contexto(**kwargs) -> ContextoLiquidacion:
    return build_contexto(**kwargs)
