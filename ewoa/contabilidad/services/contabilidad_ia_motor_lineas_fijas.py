"""
Líneas fijas del motor para contabilización IA.
"""

from __future__ import annotations

from ewoa.contabilidad.services.contabilidad_ia_activo_fijo import (
    validar_activo_fijo_ia,
)
from ewoa.contabilidad.services.contabilidad_ia_gasto import validar_gastos_ia
from ewoa.contabilidad.services.motor_reglas_contables import (  # noqa: E501
    conceptos_venta_reglas_v1,
)
from ewoa.contabilidad.services.motor_reglas_contables.activo_fijo_reglas_v1 import (
    generar_lineas_activo_fijo_desde_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
    ContextoMotorInventario,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
    generar_lineas_forma_pago_desde_contexto,
    validar_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.gasto_reglas_v1 import (
    generar_lineas_gasto_desde_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    ajustar_lineas_forma_pago_por_retenciones,
    generar_lineas_retenciones_desde_contexto,
    validar_retenciones,
)
from ewoa.contabilidad.services.motor_reglas_contables.tipo_inventario_reglas_v1 import (  # noqa: E501
    generar_lineas_tipo_inventario_desde_contexto,
    validar_tipo_inventario,
)

_SUBCAPAS_CONTRAPARTIDA_IA = frozenset({"base", "inventario", "costo"})


def validar_motor_inventario_fijas_ia(ctx: ContextoMotorInventario) -> None:
    validar_forma_pago(ctx)
    validar_retenciones(ctx)
    if ctx.es_modo_gasto:
        validar_gastos_ia(ctx)
        return
    if ctx.params_items:
        validar_tipo_inventario(ctx)
        conceptos_venta_reglas_v1.validar_conceptos_venta(ctx)
    if ctx.params_af:
        validar_activo_fijo_ia(ctx)


def _es_subcapa_contrapartida_ia(linea: LineaAsientoPropuesta) -> bool:
    regla = linea.regla_motor or {}
    if regla.get("capa") != "tipo_inventario":
        return False
    sub = str(regla.get("subcapa") or "").lower()
    return sub in _SUBCAPAS_CONTRAPARTIDA_IA


def generar_lineas_fiscales_tipo_inventario_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    lineas = generar_lineas_tipo_inventario_desde_contexto(ctx)
    return [ln for ln in lineas if not _es_subcapa_contrapartida_ia(ln)]


def generar_lineas_fiscales_gasto_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    return generar_lineas_gasto_desde_contexto(ctx, omitir_capa_base=True)


def generar_lineas_fiscales_activo_fijo_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    return generar_lineas_activo_fijo_desde_contexto(ctx, omitir_capa_activo=True)


def generar_lineas_fijas_ia_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    lineas: list[LineaAsientoPropuesta] = []
    lineas_fp = generar_lineas_forma_pago_desde_contexto(ctx)
    resultado_ret = generar_lineas_retenciones_desde_contexto(ctx)
    if resultado_ret.total_retenciones > 0:
        lineas_fp = ajustar_lineas_forma_pago_por_retenciones(
            lineas_fp,
            resultado_ret.total_retenciones,
        )
    lineas.extend(lineas_fp)
    lineas.extend(resultado_ret.lineas)
    if ctx.es_modo_gasto:
        lineas.extend(generar_lineas_fiscales_gasto_desde_contexto(ctx))
        return lineas
    if ctx.params_items:
        lineas.extend(generar_lineas_fiscales_tipo_inventario_desde_contexto(ctx))
    if ctx.params_af:
        lineas.extend(generar_lineas_fiscales_activo_fijo_desde_contexto(ctx))
    return lineas
