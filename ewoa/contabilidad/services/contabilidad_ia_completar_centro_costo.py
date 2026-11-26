"""Completa centro de costo en líneas IA cuando el PUC lo exige."""

from __future__ import annotations

from dataclasses import replace

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega_usuario,
)
from ewoa.inventory.models.documentos import Documento


def completar_centro_costo_lineas_inventario(
    lineas: list[LineaAsientoPropuesta],
    documento: Documento,
    *,
    contexto: str,
) -> list[LineaAsientoPropuesta]:
    if not lineas:
        return lineas
    cuentas: dict[int, PlanDeCuentas | None] = {}
    resultado: list[LineaAsientoPropuesta] = []
    for linea in lineas:
        if linea.centro_costo_id is not None:
            resultado.append(linea)
            continue
        cuenta_id = linea.cuenta_contable_id
        if cuenta_id not in cuentas:
            cuentas[cuenta_id] = PlanDeCuentas.objects.filter(pk=cuenta_id).first()
        cuenta = cuentas[cuenta_id]
        if cuenta is None or not cuenta.requiere_centro_costo:
            resultado.append(linea)
            continue
        cc_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto=contexto,
        )
        resultado.append(replace(linea, centro_costo_id=cc_id))
    return resultado
