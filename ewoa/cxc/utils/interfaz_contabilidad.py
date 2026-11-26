"""
Helpers de interfaz contabilidad en recibos CxC (HU-CTB-002 F4).
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import INTERFAZADO
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    SIN_INTERFAZAR as SIN_INTERFAZAR_CT,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.cxc.models.recibo import ReciboCaja, TipoDocumentoReciboChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento


def tipo_recibo_cxc_contabiliza(tipo_documento_recibo: str) -> bool:
    """True si el tipo de recibo CxC debe encolarse para contabilización (v1).

    Recibos de caja, notas crédito y notas débito CxC: requiere ``TipoComprobante``
    activo con ``cxc_recibo_de_caja``.
    """
    if tipo_documento_recibo not in (
        TipoDocumentoReciboChoices.RECIBO,
        TipoDocumentoReciboChoices.NOTA_CREDITO,
        TipoDocumentoReciboChoices.NOTA_DEBITO,
    ):
        return False
    return TipoComprobante.objects.filter(
        activo=True,
        cxc_recibo_de_caja=True,
    ).exists()


MENSAJE_RECIBO_SALDO_INICIAL_CXC = (
    "Este recibo incluye facturas de saldo inicial CxC (importación). "
    "La contabilización automática no aplica a ese tipo de documento; "
    "cobre facturas de venta (FEP) o registre el asiento manualmente."
)


def documento_es_saldo_inicial_cxc(documento: Documento) -> bool:
    tipo = documento.tipo_de_documento
    if tipo is None:
        return False
    if int(tipo.clase_documento) == TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC:
        return True
    codigo = (getattr(tipo, "codigo", None) or "").upper()
    return codigo == TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC


def recibo_cxc_incluye_saldo_inicial(recibo: ReciboCaja) -> bool:
    """True si alguna factura pagada es SICXC / clase saldo inicial CxC."""
    facturas = recibo.facturas_pagadas.select_related("documento__tipo_de_documento")
    for detalle in facturas:
        if documento_es_saldo_inicial_cxc(detalle.documento):
            return True
    return False


def recibo_cxc_tiene_detalle_contabilizable(recibo: ReciboCaja) -> bool:
    """True si hay al menos una línea pagada que no sea saldo inicial importado."""
    facturas = recibo.facturas_pagadas.select_related("documento__tipo_de_documento")
    for detalle in facturas:
        if documento_es_saldo_inicial_cxc(detalle.documento):
            continue
        if Decimal(detalle.valor_pagado or 0) > 0:
            return True
    return False


def recibo_cxc_tiene_asiento_ct_vigente(recibo: ReciboCaja | int) -> bool:
    recibo_id = recibo.pk if isinstance(recibo, ReciboCaja) else int(recibo)
    return DocumentoCt.objects.filter(
        recibo_origen_id=recibo_id,
        anulado=False,
    ).exists()


def recibo_cxc_estado_interfaz_efectivo(recibo: ReciboCaja) -> int:
    """
    Estado para UI/API: CT anulado sin reemplazo → sin contabilizar aunque el campo en
    BD siga en Interfazado (mismo criterio que inventario).
    """
    if recibo_cxc_tiene_asiento_ct_vigente(recibo):
        return INTERFAZADO
    estado = int(recibo.estado_interfaz_contabilidad)
    if estado == INTERFAZADO:
        return SIN_INTERFAZAR_CT
    return estado


def recibo_cxc_sincronizar_estado_interfaz_si_desfasado(recibo: ReciboCaja) -> int:
    efectivo = recibo_cxc_estado_interfaz_efectivo(recibo)
    if efectivo != int(recibo.estado_interfaz_contabilidad):
        ReciboCaja.objects.filter(pk=recibo.pk).update(
            estado_interfaz_contabilidad=efectivo,
        )
        recibo.estado_interfaz_contabilidad = efectivo
    return efectivo


def recibo_cxc_tiene_movimiento_contable(recibo: ReciboCaja) -> bool:
    if (recibo.valor_anticipo_aplicado or 0) > 0:
        return True
    if recibo.cuentas_bancarias.filter(valor_recibido__gt=0).exists():
        return True
    if recibo.facturas_pagadas.exists():
        return True
    return False
