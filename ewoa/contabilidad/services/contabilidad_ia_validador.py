"""
Validación de respuesta LLM para contabilización IA inventario.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.contabilidad_ia_contexto_inventario import (
    normalizar_entero,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable


class ContabilidadIaValidacionError(Exception):
    def __init__(self, mensajes: list[str]):
        self.mensajes = mensajes
        super().__init__("; ".join(mensajes))


def _sumar_naturaleza(
    lineas: list[LineaAsientoPropuesta],
) -> tuple[Decimal, Decimal]:
    debitos = Decimal("0")
    creditos = Decimal("0")
    for linea in lineas:
        valor = Decimal(normalizar_entero(linea.valor_movimiento))
        if linea.debito_credito == DebitoCreditoChoices.DEBITO:
            debitos += valor
        else:
            creditos += valor
    return debitos, creditos


def validar_respuesta_ia(  # pylint: disable=too-many-locals,too-many-branches
    *,
    resultado: dict[str, Any],
    lineas_fijas: list[LineaAsientoPropuesta],
    codigos_permitidos: set[str],
    solo_lineas_fijas: bool = False,
) -> None:
    errores: list[str] = []
    lineas = resultado.get("lineas") or []
    if not isinstance(lineas, list):
        raise ContabilidadIaValidacionError(
            ["La respuesta de la IA no incluye el arreglo de líneas contables."]
        )

    ia_items: list[dict[str, Any]] = []
    for item in lineas:
        if not isinstance(item, dict):
            continue
        origen = str(item.get("origen") or "ia").lower()
        if origen in {"linea_fija", "forma_pago", "motor_fiscal", "regla_impuesto"}:
            continue
        ia_items.append(item)

    deb_f, cred_f = _sumar_naturaleza(lineas_fijas)
    if solo_lineas_fijas:
        if ia_items:
            errores.append(
                "En cartera CxC no se admiten líneas IA; el asiento va en "
                "lineas_fijas."
            )
        if abs(deb_f - cred_f) > Decimal("0.01"):
            errores.append(
                "Los débitos y créditos del asiento propuesto no son iguales."
            )
        if errores:
            raise ContabilidadIaValidacionError(errores)
        return

    if not ia_items:
        errores.append(
            "El modelo no devolvió líneas de contrapartida para cuadrar el asiento."
        )

    debitos = Decimal("0")
    creditos = Decimal("0")
    debitos += deb_f
    creditos += cred_f

    for item in ia_items:
        cuenta = str(item.get("cuenta") or "").strip()
        nat = str(item.get("naturaleza") or "").upper()
        valor = normalizar_monto_contable(item.get("valor") or 0)
        if cuenta not in codigos_permitidos:
            errores.append(
                f"La cuenta {cuenta} no está en el plan de cuentas permitido "
                "para esta operación."
            )
        row = PlanDeCuentas.objects.filter(
            cuenta_contable=cuenta,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        ).first()
        if row is None:
            errores.append(
                f"La cuenta {cuenta} no existe o no es de tipo detalle en el PUC."
            )
        if nat == "D":
            debitos += valor
        elif nat == "C":
            creditos += valor
        else:
            errores.append(f"Naturaleza inválida en línea {cuenta}.")

    if abs(debitos - creditos) > Decimal("0.01"):
        errores.append("Los débitos y créditos del asiento propuesto no son iguales.")

    if errores:
        raise ContabilidadIaValidacionError(errores)
