"""
Helpers de interfaz contabilidad en egresos CxP (HU-CTB-002 F5).
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import INTERFAZADO
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    SIN_INTERFAZAR as SIN_INTERFAZAR_CT,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.cxp.models.egreso_pago import EgresoPago, TipoDocumentoEgresoChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento


def tipo_egreso_cxp_contabiliza(tipo_documento_egreso: int) -> bool:
    """True si el tipo de egreso CxP debe encolarse para contabilización (v1).

    Pago/egreso y notas crédito: requiere ``TipoComprobante`` activo con
    ``cxp_comprobante_de_egreso``.
    """
    if tipo_documento_egreso not in (
        TipoDocumentoEgresoChoices.PAGO_EGRESO,
        TipoDocumentoEgresoChoices.NOTA_CREDITO,
    ):
        return False
    return TipoComprobante.objects.filter(
        activo=True,
        cxp_comprobante_de_egreso=True,
    ).exists()


MENSAJE_EGRESO_SALDO_INICIAL_CXP = (
    "Este egreso incluye obligaciones de saldo inicial CxP (importación). "
    "La contabilización automática no aplica; pague facturas de compra (FCP) "
    "o registre el asiento manualmente."
)


def documento_es_saldo_inicial_cxp(documento: Documento) -> bool:
    tipo = documento.tipo_de_documento
    if tipo is None:
        return False
    if int(tipo.clase_documento) == TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP:
        return True
    codigo = (getattr(tipo, "codigo", None) or "").upper()
    return codigo == TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXP


def egreso_cxp_incluye_saldo_inicial(egreso: EgresoPago) -> bool:
    obligaciones = egreso.obligaciones_pagadas.select_related(
        "documento__tipo_de_documento"
    )
    for detalle in obligaciones:
        if documento_es_saldo_inicial_cxp(detalle.documento):
            return True
    return False


def egreso_cxp_tiene_detalle_contabilizable(egreso: EgresoPago) -> bool:
    """True si hay al menos una obligación pagada que no sea saldo inicial."""
    obligaciones = egreso.obligaciones_pagadas.select_related(
        "documento__tipo_de_documento"
    )
    for detalle in obligaciones:
        if documento_es_saldo_inicial_cxp(detalle.documento):
            continue
        if Decimal(detalle.valor_pagado or 0) > 0:
            return True
    return False


def egreso_cxp_tiene_asiento_ct_vigente(egreso: EgresoPago | int) -> bool:
    egreso_id = egreso.pk if isinstance(egreso, EgresoPago) else int(egreso)
    return DocumentoCt.objects.filter(
        comp_egreso_origen_id=egreso_id,
        anulado=False,
    ).exists()


def egreso_cxp_estado_interfaz_efectivo(egreso: EgresoPago) -> int:
    if egreso_cxp_tiene_asiento_ct_vigente(egreso):
        return INTERFAZADO
    estado = int(egreso.estado_interfaz_contabilidad)
    if estado == INTERFAZADO:
        return SIN_INTERFAZAR_CT
    return estado


def egreso_cxp_sincronizar_estado_interfaz_si_desfasado(egreso: EgresoPago) -> int:
    efectivo = egreso_cxp_estado_interfaz_efectivo(egreso)
    if efectivo != int(egreso.estado_interfaz_contabilidad):
        EgresoPago.objects.filter(pk=egreso.pk).update(
            estado_interfaz_contabilidad=efectivo,
        )
        egreso.estado_interfaz_contabilidad = efectivo
    return efectivo


def egreso_cxp_tiene_movimiento_contable(egreso: EgresoPago) -> bool:
    if (egreso.valor_anticipo_aplicado or 0) > 0:
        return True
    if egreso.cuentas_bancarias.filter(valor_pagado__gt=0).exists():
        return True
    if egreso.obligaciones_pagadas.exists():
        return True
    return False


def tipo_egreso_cxp_payload(tipo_documento_egreso: int) -> str:
    if tipo_documento_egreso == TipoDocumentoEgresoChoices.PAGO_EGRESO:
        return "comprobante_egreso"
    if tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO:
        return "nota_credito"
    return str(tipo_documento_egreso)
