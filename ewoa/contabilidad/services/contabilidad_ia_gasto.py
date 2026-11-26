"""
Preparación y validación de gastos para contabilización IA (sin cuenta gasto fija).
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
    GastoImpuestoIbuaCuentaContable,
    GastoImpuestoIcuiCuentaContable,
)
from ewoa.contabilidad.services.motor_reglas_contables.gasto_reglas_v1 import (
    ParametrosLineaGasto,
    _etiqueta_gasto,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    formato_importe,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable

if TYPE_CHECKING:
    from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
        ContextoMotorInventario,
    )


def preparar_gastos_ia(ctx: ContextoMotorInventario) -> list[ParametrosLineaGasto]:
    """Resuelve parametrización por línea sin exigir cuenta de gasto (la elige la IA).

    Si no hay fila en ``GastoCuentaContable``, solo se permite cuando no hay IVA en la
    línea; el impuesto al consumo se valida de forma global en ``validar_gastos_ia``.
    """
    params: list[ParametrosLineaGasto] = []
    doc_label = etiqueta_documento(ctx.documento)
    for linea in ctx.lineas_gasto:
        registro = (
            GastoCuentaContable.objects.filter(gasto_id=linea.gasto_id)
            .select_related(
                "gasto",
                "cuenta_contable_gasto",
                "cuenta_contable_iva",
            )
            .first()
        )
        valor_iva = normalizar_monto_contable(linea.valor_iva or 0)
        if registro is None:
            if valor_iva > 0:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_071",
                    (
                        f"En {doc_label}, {_etiqueta_gasto(linea)} tiene IVA "
                        f"({formato_importe(valor_iva)}) pero no tiene cuenta de IVA "
                        "configurada. Configure la cuenta de IVA en Contabilidad → "
                        "Contabilización automática → Gastos "
                        "o quite el IVA del detalle."
                    ),
                )
            registro = GastoCuentaContable(gasto_id=linea.gasto_id)
        params.append(ParametrosLineaGasto(linea=linea, registro=registro))
    return params


def validar_gastos_ia(ctx: ContextoMotorInventario) -> None:
    """
    Igual que ``validar_gastos`` del motor, sin exigir cuenta de gasto parametrizada.
    """
    doc_label = etiqueta_documento(ctx.documento)
    if not ctx.params_gastos:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_073",
            (
                f"{doc_label} no tiene gastos en el detalle para contabilizar. "
                "Agregue al menos un gasto antes de contabilizar."
            ),
        )

    if not ctx.naturaleza_fp:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_003",
            (
                f"{doc_label} no se puede contabilizar como documento de gastos: "
                "la clase de documento no tiene naturaleza contable definida."
            ),
        )

    requiere_inc = any(
        Decimal(p.linea.valor_consumo or 0) > 0 for p in ctx.params_gastos
    )
    if requiere_inc:
        cuenta_inc = (
            GastoImpuestoConsumoCuentaContable.objects.select_related("cuenta_contable")
            .order_by("id")
            .first()
        )
        if cuenta_inc is None or cuenta_inc.cuenta_contable_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_072",
                (
                    f"En {doc_label} hay impuesto al consumo en el detalle de gastos, "
                    "pero no hay una cuenta contable global configurada. "
                    "Configúrela en Contabilidad → Contabilización automática → Gastos "
                    "(impuesto al consumo)."
                ),
            )
        ctx.cuenta_inc_gasto = cuenta_inc.cuenta_contable

    requiere_icui = any(Decimal(p.linea.valor_icui or 0) > 0 for p in ctx.params_gastos)
    if requiere_icui:
        cuenta_icui = (
            GastoImpuestoIcuiCuentaContable.objects.select_related("cuenta_contable")
            .order_by("id")
            .first()
        )
        if cuenta_icui is None or cuenta_icui.cuenta_contable_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_077",
                (
                    f"En {doc_label} hay ICUI en el detalle de gastos, "
                    "pero no hay una cuenta contable global configurada."
                ),
            )
        ctx.cuenta_icui_gasto = cuenta_icui.cuenta_contable

    requiere_ibua = any(Decimal(p.linea.valor_ibua or 0) > 0 for p in ctx.params_gastos)
    if requiere_ibua:
        cuenta_ibua = (
            GastoImpuestoIbuaCuentaContable.objects.select_related("cuenta_contable")
            .order_by("id")
            .first()
        )
        if cuenta_ibua is None or cuenta_ibua.cuenta_contable_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_078",
                (
                    f"En {doc_label} hay IBUA en el detalle de gastos, "
                    "pero no hay una cuenta contable global configurada."
                ),
            )
        ctx.cuenta_ibua_gasto = cuenta_ibua.cuenta_contable

    for param in ctx.params_gastos:
        linea = param.linea
        registro = param.registro
        gasto_label = _etiqueta_gasto(linea)
        valor_base = normalizar_monto_contable(linea.valor_base or 0)
        if valor_base <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_074",
                (
                    f"En {doc_label}, {gasto_label} no tiene valor base para "
                    "contabilizar. Indique un valor base mayor a cero."
                ),
            )

        valor_iva = normalizar_monto_contable(linea.valor_iva or 0)
        if valor_iva > 0 and registro.cuenta_contable_iva_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_071",
                (
                    f"En {doc_label}, {gasto_label} tiene IVA "
                    f"({formato_importe(valor_iva)}) pero no tiene cuenta de IVA "
                    "configurada. Asigne la cuenta de IVA en Contabilidad → "
                    "Contabilización automática → Gastos o quite el IVA del detalle."
                ),
            )
