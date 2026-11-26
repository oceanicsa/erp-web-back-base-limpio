"""Motor de reglas v1 — líneas de activo fijo en documentos de compra (HU-AF-05).

Por cada ``ActivoFijoDocumento``:
- Débito cuenta activo (base sin IVA)
- Débito cuenta IVA (si valor_iva >0)

La contrapartida (proveedores / CxP) la genera el extractor de forma de pago.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega,
    etiqueta_documento,
    observaciones_activo_fijo,
    regla_motor_activo_fijo,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta

CAPA_ACTIVO = "activo_fijo"
CAPA_IVA_AF = "iva_af"


@dataclass(frozen=True)
class ParametrosLineaActivoFijo:
    linea_af: ActivoFijoDocumento
    registro: TipoActivoFijoCuentaContable
    base: Decimal
    valor_iva: Decimal


def _naturaleza_base_e_impuestos(naturaleza_fp: str) -> str:
    return naturaleza_opuesta(naturaleza_fp)


def _valor_base_linea(linea: ActivoFijoDocumento) -> Decimal:
    total = Decimal(linea.valor_total or 0)
    iva = Decimal(linea.valor_iva or 0)
    if total > iva:
        return normalizar_monto_contable(total - iva)
    subtotal = Decimal(linea.cantidad or 0) * Decimal(linea.valor_unitario or 0)
    descuento = Decimal(linea.descuento_total or 0)
    return normalizar_monto_contable(subtotal - descuento)


def _tercero_id(documento, cuenta: PlanDeCuentas | None) -> int | None:
    if cuenta is not None and cuenta.requiere_nit:
        return documento.tercero_id
    return documento.tercero_id


def _obtener_activos_de_documento(documento) -> list[ActivoFijoDocumento]:
    return list(
        ActivoFijoDocumento.objects.filter(documento=documento)
        .select_related(
            "activo_fijo__regla_depreciacion",
            "bodega",
        )
        .order_by("id")
    )


def _codigo_activo(activo) -> str:
    return (activo.codigo or "").strip() or f"ID {activo.pk}"


def _obtener_y_validar_activo(
    linea: ActivoFijoDocumento,
    *,
    doc_label: str,
):
    activo = linea.activo_fijo
    if activo is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_040",
            (
                f"En {doc_label} hay un activo fijo en el detalle sin identificar. "
                "Revise el detalle de la factura y seleccione el activo fijo correspondiente."
            ),
        )
    return activo


def _obtener_y_validar_tipo_activo(activo, *, doc_label: str) -> int:
    tipo_id = activo.regla_depreciacion_id
    if tipo_id is None:
        codigo_activo = _codigo_activo(activo)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_040",
            (
                f'En {doc_label}, el activo fijo "{codigo_activo}" no tiene tipo de activo asignado. '
                "Asígnele un tipo en el maestro de activos fijos antes de contabilizar."
            ),
        )
    return tipo_id


def _obtener_y_validar_cuenta_ct_tipo_activo(
    tipo_id: int,
    *,
    activo,
    doc_label: str,
) -> TipoActivoFijoCuentaContable:
    registro = (
        TipoActivoFijoCuentaContable.objects.filter(tipo_activo_fijo_id=tipo_id)
        .select_related(
            "tipo_activo_fijo",
            "cuenta_contable_activo",
            "cuenta_contable_iva",
        )
        .first()
    )
    if registro is None:
        tipo = activo.regla_depreciacion
        tipo_desc = (
            getattr(tipo, "descripcion", None)
            or getattr(tipo, "codigo", None)
            or f"ID {tipo_id}"
        )
        codigo_activo = _codigo_activo(activo)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_041",
            (
                f'En {doc_label}, el activo fijo "{codigo_activo}" (tipo "{tipo_desc}") '
                "no tiene cuentas contables configuradas para la compra. "
                "Asigne la cuenta del activo y la de IVA para ese tipo en "
                "Contabilidad → Utilidades → Parámetros → Tipos activo fijo."
            ),
        )
    return registro


def _obtener_y_validar_valor_activo(
    linea: ActivoFijoDocumento,
    *,
    activo,
    doc_label: str,
) -> tuple[Decimal, Decimal]:
    base = _valor_base_linea(linea)
    valor_iva = normalizar_monto_contable(linea.valor_iva or 0)
    if base <= 0:
        codigo_activo = _codigo_activo(activo)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_042",
            (
                f'En {doc_label}, el activo fijo "{codigo_activo}" '
                "no tiene valor base para contabilizar. "
                "Revise la cantidad, el valor unitario o los descuentos."
            ),
        )
    return base, valor_iva


def _linea(
    *,
    cuenta_id: int,
    valor: Decimal,
    naturaleza: str,
    documento,
    linea_af: ActivoFijoDocumento,
    cuenta: PlanDeCuentas | None,
    capa: str,
) -> LineaAsientoPropuesta | None:
    monto = normalizar_monto_contable(valor)
    if monto <= 0:
        return None
    activo = linea_af.activo_fijo
    tipo = getattr(activo, "regla_depreciacion", None)
    capa_label = "activo fijo" if capa == CAPA_ACTIVO else "IVA de activo fijo"
    return LineaAsientoPropuesta(
        cuenta_contable_id=cuenta_id,
        valor_movimiento=monto,
        debito_credito=naturaleza,
        tercero_id=_tercero_id(documento, cuenta),
        centro_costo_id=centro_costo_id_para_cuenta_desde_bodega(
            bodega=linea_af.bodega,
            cuenta=cuenta,
            contexto=(
                f"En {etiqueta_documento(documento)}, el {capa_label} "
                f'"{getattr(activo, "codigo", "")}"'
            ),
        ),
        observaciones=observaciones_activo_fijo(
            capa=capa,
            linea_af=linea_af,
            activo_fijo=activo,
            tipo_activo=tipo,
            cuenta=cuenta,
        ),
        regla_motor=regla_motor_activo_fijo(
            capa=capa,
            linea_af=linea_af,
            activo_fijo=activo,
            tipo_activo=tipo,
        ),
        documento_item_id=None,
    )


def preparar_activo_fijo(ctx) -> list[ParametrosLineaActivoFijo]:
    lineas_af = _obtener_activos_de_documento(ctx.documento)
    ctx.lineas_af = lineas_af
    if not lineas_af:
        return []

    doc_label = etiqueta_documento(ctx.documento)
    params: list[ParametrosLineaActivoFijo] = []
    for linea in lineas_af:
        activo = _obtener_y_validar_activo(linea, doc_label=doc_label)
        tipo_id = _obtener_y_validar_tipo_activo(activo, doc_label=doc_label)
        registro = _obtener_y_validar_cuenta_ct_tipo_activo(
            tipo_id,
            activo=activo,
            doc_label=doc_label,
        )
        base, valor_iva = _obtener_y_validar_valor_activo(
            linea,
            activo=activo,
            doc_label=doc_label,
        )
        params.append(
            ParametrosLineaActivoFijo(
                linea_af=linea,
                registro=registro,
                base=base,
                valor_iva=valor_iva,
            )
        )
    return params


def validar_activo_fijo(ctx) -> None:
    """
    Fase validación — parametrización AF ya resuelta en preparar.
    """
    if not getattr(ctx, "params_af", None):
        return
    doc_label = etiqueta_documento(ctx.documento)
    for param in ctx.params_af:
        registro = param.registro
        activo = param.linea_af.activo_fijo
        codigo_activo = (
            (getattr(activo, "codigo", None) or "").strip()
            if activo is not None
            else ""
        ) or "sin código"
        tipo_desc = registro.tipo_activo_fijo_desc or "sin nombre"

        if registro.cuenta_contable_activo_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_041",
                (
                    f"En {doc_label}, falta la cuenta contable del activo para el tipo "
                    f'"{tipo_desc}" (activo fijo "{codigo_activo}"). '
                    "Asigne esa cuenta en Contabilidad → Utilidades → Parámetros "
                    "→ Tipos activo fijo."
                ),
            )
        if param.valor_iva > 0 and registro.cuenta_contable_iva_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_041",
                (
                    f'En {doc_label}, el activo fijo "{codigo_activo}" tiene IVA, '
                    f'pero el tipo "{tipo_desc}" no tiene cuenta de IVA configurada. '
                    "Asigne la cuenta de IVA en Contabilidad → Utilidades → Parámetros "
                    "→ Tipos activo fijo, o quite el IVA del detalle."
                ),
            )


def generar_lineas_activo_fijo_desde_contexto(
    ctx,
    *,
    omitir_capa_activo: bool = False,
) -> list[LineaAsientoPropuesta]:
    """
    Fase generación — capas activo fijo (base + IVA).
    """
    if not getattr(ctx, "params_af", None):
        return []

    documento = ctx.documento
    naturaleza = _naturaleza_base_e_impuestos(ctx.naturaleza_fp)
    lineas: list[LineaAsientoPropuesta] = []

    for param in ctx.params_af:
        registro = param.registro
        if not omitir_capa_activo:
            linea_activo = _linea(
                cuenta_id=registro.cuenta_contable_activo_id,
                valor=param.base,
                naturaleza=naturaleza,
                documento=documento,
                linea_af=param.linea_af,
                cuenta=registro.cuenta_contable_activo,
                capa=CAPA_ACTIVO,
            )
            if linea_activo:
                lineas.append(linea_activo)

        if param.valor_iva > 0:
            linea_iva = _linea(
                cuenta_id=registro.cuenta_contable_iva_id,
                valor=param.valor_iva,
                naturaleza=naturaleza,
                documento=documento,
                linea_af=param.linea_af,
                cuenta=registro.cuenta_contable_iva,
                capa=CAPA_IVA_AF,
            )
            if linea_iva:
                lineas.append(linea_iva)

    return lineas
