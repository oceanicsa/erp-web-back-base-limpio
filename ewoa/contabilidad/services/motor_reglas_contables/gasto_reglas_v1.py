"""Motor de reglas v1 — facturas de compra en modo Gastos (HU-04).

RN-14:
- Débito: cuenta(s) de gasto por valor base de cada línea.
- Débito: cuenta de IVA por línea (si valor_iva > 0).
- Débito: cuenta global de impuesto al consumo (si valor_consumo > 0).
- Débito: cuenta global ICUI / IBUA (si valor_icui o valor_ibua > 0).
- Crédito: cuenta de gasto (crédito) parametrizada por ítem (no forma de pago).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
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
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega_usuario,
    etiqueta_documento,
    formato_importe,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.gasto_documento import GastoDocumento

if TYPE_CHECKING:
    from ewoa.contabilidad.services.motor_reglas_contables import (
        contexto_motor_inventario,
    )

    ContextoMotorInventario = contexto_motor_inventario.ContextoMotorInventario

CAPA_BASE = "base"
CAPA_IVA = "iva"
CAPA_INC = "inc"
CAPA_ICUI = "icui"
CAPA_IBUA = "ibua"
CAPA_CONTRAPARTIDA = "contrapartida"


@dataclass(frozen=True)
class ParametrosLineaGasto:
    """Empareja una línea de detalle de gasto con su parametrización contable.

    ``linea``: registro ``GastoDocumento`` del documento origen. ``registro``: cuentas
    de gasto/IVA en ``GastoCuentaContable`` para ese gasto.
    """

    linea: GastoDocumento
    registro: GastoCuentaContable


def _etiqueta_gasto(linea: GastoDocumento) -> str:
    """
    Nombre legible del gasto para mensajes al usuario (sin jerga de «línea»).
    """
    gasto = linea.gasto
    if gasto is None:
        return "un gasto del detalle"
    codigo = (gasto.codigo or "").strip()
    nombre = (gasto.nombre or "").strip()
    if codigo and nombre:
        return f'el gasto "{nombre}" ({codigo})'
    if nombre:
        return f'el gasto "{nombre}"'
    if codigo:
        return f'el gasto "{codigo}"'
    return "un gasto del detalle"


def observaciones_gasto(
    *,
    capa: str,
    linea: GastoDocumento,
    cuenta: PlanDeCuentas | None,
) -> str:
    """
    Ya no se persiste texto técnico en observaciones.
    """
    return ""


def regla_motor_gasto(
    *,
    capa: str,
    linea: GastoDocumento,
) -> dict:
    return {
        "capa": "gasto",
        "subcapa": capa,
        "gasto_doc_id": linea.pk,
        "gasto_id": linea.gasto_id,
    }


def preparar_gastos(ctx: ContextoMotorInventario) -> list[ParametrosLineaGasto]:
    """Fase preparar — resuelve ``GastoCuentaContable`` por cada ``GastoDocumento``.

    ``ctx`` es el ``ContextoMotorInventario`` ya cargado en modo gasto
    (``ctx.lineas_gasto`` poblado). Si falta parametrización → CTBEVT_070 (documento
    pendiente por configurar).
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
                "cuenta_contable_contrapartida",
            )
            .first()
        )
        if registro is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_070",
                (
                    f"En {doc_label}, {_etiqueta_gasto(linea)} no tiene "
                    "cuenta contable configurada. "
                    "Configure en Contabilización automática → Gastos."
                ),
            )
        params.append(ParametrosLineaGasto(linea=linea, registro=registro))
    return params


def validar_gastos(  # pylint: disable=too-many-branches
    ctx: ContextoMotorInventario,
) -> None:
    """Fase validar — comprueba naturaleza, cuentas de gasto/IVA e INC global.

    No genera líneas. Puede setear cuentas globales INC/ICUI/IBUA. Errores típicos:
    CTBEVT_070/071/072/073/074/077/078/003.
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

    # La naturaleza del gasto es la opuesta a la FP (FC/DS → D; NC compra → C).
    # La familia compra ya se validó en el contexto (CTBEVT_075).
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
                    "El documento queda pendiente por configurar. "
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
                    "pero no hay una cuenta contable global configurada. "
                    "Configúrela en Contabilidad → Contabilización automática → "
                    "Gastos (ICUI)."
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
                    "pero no hay una cuenta contable global configurada. "
                    "Configúrela en Contabilidad → Contabilización automática → "
                    "Gastos (IBUA)."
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
                    f"En {doc_label}, {gasto_label} no tiene valor base "
                    "para contabilizar. Indique un valor base mayor a cero."
                ),
            )

        if registro.cuenta_contable_gasto_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_070",
                (
                    f"En {doc_label}, {gasto_label} no tiene cuenta de gasto "
                    "configurada. Configure en Contabilización automática → Gastos."
                ),
            )
        if registro.cuenta_contable_contrapartida_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_079",
                (
                    f"En {doc_label}, {gasto_label} no tiene cuenta de gasto "
                    "(crédito) configurada. "
                    "Asígnela en Contabilización automática → Gastos."
                ),
            )

        valor_iva = normalizar_monto_contable(linea.valor_iva or 0)
        if valor_iva > 0 and registro.cuenta_contable_iva_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_071",
                (
                    f"En {doc_label}, {gasto_label} tiene IVA "
                    f"({formato_importe(valor_iva)}) sin cuenta de IVA. "
                    "Asigne la cuenta en Contabilización automática → Gastos "
                    "o quite el IVA del detalle."
                ),
            )


def generar_lineas_gasto_desde_contexto(  # pylint: disable=too-many-locals
    ctx: ContextoMotorInventario,
    *,
    omitir_capa_base: bool = False,
) -> list[LineaAsientoPropuesta]:
    """Fase generar — construye líneas de base, IVA e impuesto al consumo.

    Naturaleza: opuesta a la FP (FC/DS → Débito; NC compra / nota ajuste → Crédito).
    ``ctx`` debe venir ya validado (``params_gastos`` y cuentas globales INC/ICUI/IBUA).
    El tercero de cada línea es el del documento (misma convención que FP / TI hoy).
    Las retenciones reducen la forma de pago en el orquestador del motor (no la base).
    """
    lineas: list[LineaAsientoPropuesta] = []
    naturaleza = naturaleza_opuesta(ctx.naturaleza_fp)
    documento: Documento = ctx.documento
    doc_label = etiqueta_documento(documento)
    # Convención actual del motor: siempre el tercero de cabecera (no por cuenta).
    tercero_id = documento.tercero_id

    for param in ctx.params_gastos:
        linea = param.linea
        registro = param.registro
        gasto_label = _etiqueta_gasto(linea)

        if not omitir_capa_base:
            valor_base = normalizar_monto_contable(linea.valor_base or 0)
            cuenta_gasto = registro.cuenta_contable_gasto
            centro_base = centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta_gasto,
                contexto=f"En {doc_label}, {gasto_label} (cuenta de gasto)",
            )
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_gasto.id,
                    valor_movimiento=valor_base,
                    debito_credito=naturaleza,
                    tercero_id=tercero_id,
                    centro_costo_id=centro_base,
                    observaciones=observaciones_gasto(
                        capa=CAPA_BASE,
                        linea=linea,
                        cuenta=cuenta_gasto,
                    ),
                    regla_motor=regla_motor_gasto(
                        capa=CAPA_BASE,
                        linea=linea,
                    ),
                )
            )

        valor_iva = normalizar_monto_contable(linea.valor_iva or 0)
        if valor_iva > 0:
            cuenta_iva = registro.cuenta_contable_iva
            centro_iva = centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta_iva,
                contexto=f"En {doc_label}, {gasto_label} (cuenta de IVA)",
            )
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_iva.id,
                    valor_movimiento=valor_iva,
                    debito_credito=naturaleza,
                    tercero_id=tercero_id,
                    centro_costo_id=centro_iva,
                    observaciones=observaciones_gasto(
                        capa=CAPA_IVA,
                        linea=linea,
                        cuenta=cuenta_iva,
                    ),
                    regla_motor=regla_motor_gasto(
                        capa=CAPA_IVA,
                        linea=linea,
                    ),
                )
            )

        valor_consumo = normalizar_monto_contable(linea.valor_consumo or 0)
        if valor_consumo > 0:
            cuenta_inc = ctx.cuenta_inc_gasto
            centro_inc = centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta_inc,
                contexto=f"En {doc_label}, {gasto_label} (impuesto al consumo)",
            )
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_inc.id,
                    valor_movimiento=valor_consumo,
                    debito_credito=naturaleza,
                    tercero_id=tercero_id,
                    centro_costo_id=centro_inc,
                    observaciones=observaciones_gasto(
                        capa=CAPA_INC,
                        linea=linea,
                        cuenta=cuenta_inc,
                    ),
                    regla_motor=regla_motor_gasto(
                        capa=CAPA_INC,
                        linea=linea,
                    ),
                )
            )

        valor_icui = normalizar_monto_contable(linea.valor_icui or 0)
        if valor_icui > 0:
            cuenta_icui = ctx.cuenta_icui_gasto
            centro_icui = centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta_icui,
                contexto=f"En {doc_label}, {gasto_label} (ICUI)",
            )
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_icui.id,
                    valor_movimiento=valor_icui,
                    debito_credito=naturaleza,
                    tercero_id=tercero_id,
                    centro_costo_id=centro_icui,
                    observaciones=observaciones_gasto(
                        capa=CAPA_ICUI,
                        linea=linea,
                        cuenta=cuenta_icui,
                    ),
                    regla_motor=regla_motor_gasto(
                        capa=CAPA_ICUI,
                        linea=linea,
                    ),
                )
            )

        valor_ibua = normalizar_monto_contable(linea.valor_ibua or 0)
        if valor_ibua > 0:
            cuenta_ibua = ctx.cuenta_ibua_gasto
            centro_ibua = centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta_ibua,
                contexto=f"En {doc_label}, {gasto_label} (IBUA)",
            )
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_ibua.id,
                    valor_movimiento=valor_ibua,
                    debito_credito=naturaleza,
                    tercero_id=tercero_id,
                    centro_costo_id=centro_ibua,
                    observaciones=observaciones_gasto(
                        capa=CAPA_IBUA,
                        linea=linea,
                        cuenta=cuenta_ibua,
                    ),
                    regla_motor=regla_motor_gasto(
                        capa=CAPA_IBUA,
                        linea=linea,
                    ),
                )
            )

    return lineas


def generar_lineas_contrapartida_gasto_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    """
    Crédito por línea: suma ``valor_total`` por cuenta de gasto (crédito).
    """
    # pylint: disable=too-many-locals
    documento: Documento = ctx.documento
    doc_label = etiqueta_documento(documento)
    tercero_id = documento.tercero_id
    naturaleza = ctx.naturaleza_fp
    montos_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
    cuenta_por_id: dict[int, PlanDeCuentas] = {}

    for param in ctx.params_gastos:
        linea = param.linea
        registro = param.registro
        gasto_label = _etiqueta_gasto(linea)
        cuenta = registro.cuenta_contable_contrapartida
        if cuenta is None or registro.cuenta_contable_contrapartida_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_079",
                (
                    f"En {doc_label}, {gasto_label} no tiene cuenta de gasto "
                    "(crédito) configurada. "
                    "Asígnela en Contabilización automática → Gastos."
                ),
            )
        monto = normalizar_monto_contable(linea.valor_total or 0)
        if monto <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_074",
                (
                    f"En {doc_label}, {gasto_label} no tiene valor para "
                    "contabilizar la cuenta de gasto (crédito)."
                ),
            )
        cuenta_id = cuenta.id
        montos_por_cuenta[cuenta_id] += monto
        cuenta_por_id[cuenta_id] = cuenta

    lineas: list[LineaAsientoPropuesta] = []
    for cuenta_id, monto in sorted(
        montos_por_cuenta.items(),
        key=lambda par: par[0],
    ):
        cuenta = cuenta_por_id[cuenta_id]
        centro = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto=f"En {doc_label} (cuenta gasto crédito)",
        )
        lineas.append(
            LineaAsientoPropuesta(
                cuenta_contable_id=cuenta_id,
                valor_movimiento=monto,
                debito_credito=naturaleza,
                tercero_id=tercero_id,
                centro_costo_id=centro,
                observaciones="",
                regla_motor={"capa": "gasto", "subcapa": CAPA_CONTRAPARTIDA},
            )
        )
    return lineas
