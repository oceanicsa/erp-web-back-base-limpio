"""
Operación contable IA para recibos de caja CxC.
"""

from __future__ import annotations

from ewoa.cxc.models.recibo import ReciboCaja, TipoDocumentoReciboChoices


def resolver_operacion_contabilidad_ia_cxc(recibo: ReciboCaja) -> str:
    tipo = str(recibo.tipo_documento_recibo or "")
    if tipo == TipoDocumentoReciboChoices.NOTA_CREDITO:
        return "nota_credito_cartera"
    if tipo == TipoDocumentoReciboChoices.NOTA_DEBITO:
        return "nota_debito_cartera"
    if tipo == TipoDocumentoReciboChoices.RECIBO:
        return "recaudo_cartera"
    return "otro"
