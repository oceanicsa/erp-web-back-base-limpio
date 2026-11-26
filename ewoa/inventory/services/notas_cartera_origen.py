"""NC/ND de inventario aplicadas a la factura origen en cartera (CxC y CxP)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence

from django.core.exceptions import ObjectDoesNotExist

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento

ZERO = Decimal("0")

CLASES_NC = frozenset(
    {
        TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
    }
)
CLASES_ND = frozenset(
    {
        TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    }
)


def es_nota_credito(clase: int) -> bool:
    return clase in CLASES_NC


def es_nota_debito(clase: int) -> bool:
    return clase in CLASES_ND


def es_nota(clase: int) -> bool:
    return es_nota_credito(clase) or es_nota_debito(clase)


def se_lista_como_fila_cartera(clase: int, factura_origen_id: Optional[int]) -> bool:
    """La NC nunca es fila. La ND con factura origen se pliega en esa factura."""
    if es_nota_credito(clase):
        return False
    if es_nota_debito(clase) and factura_origen_id:
        return False
    return True


def cartera_row(documento: Documento, related_attr: str):
    try:
        return getattr(documento, related_attr)
    except (ObjectDoesNotExist, AttributeError):
        return None


def aplicar_monto_en_fila_origen(row, monto: Decimal, *, es_nc: bool) -> Decimal:
    monto = abs(Decimal(str(monto)))
    if es_nc:
        row.valor_notas_credito = (row.valor_notas_credito or ZERO) + monto
        row.saldo = max(ZERO, (row.saldo or ZERO) - monto)
    else:
        row.valor_notas_debito = (row.valor_notas_debito or ZERO) + monto
        row.saldo = (row.saldo or ZERO) + monto
    return row.saldo


def revertir_monto_en_fila_origen(row, monto: Decimal, *, es_nc: bool) -> Decimal:
    monto = abs(Decimal(str(monto)))
    if es_nc:
        row.valor_notas_credito = max(ZERO, (row.valor_notas_credito or ZERO) - monto)
        row.saldo = (row.saldo or ZERO) + monto
    else:
        row.valor_notas_debito = max(ZERO, (row.valor_notas_debito or ZERO) - monto)
        row.saldo = max(ZERO, (row.saldo or ZERO) - monto)
    return row.saldo


def valores_stub_o_propia(
    *, es_nc: bool, tiene_origen: bool, monto: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    """valor_notas_credito, valor_notas_debito, saldo de la fila de la nota."""
    monto = abs(Decimal(str(monto)))
    if es_nc or tiene_origen:
        return ZERO, ZERO, ZERO
    return ZERO, monto, monto


def ajuste_saldo_notas_hijas(notas: Iterable[Documento], related_attr: str) -> Decimal:
    """Datos viejos: la nota tiene saldo propio. Datos nuevos: saldo 0 (ya está en origen)."""
    ajuste = ZERO
    for nota in notas:
        clase = nota.tipo_de_documento.clase_documento
        row = cartera_row(nota, related_attr)
        if row is None:
            continue
        saldo_propio = row.saldo or ZERO
        if saldo_propio <= 0:
            continue
        if es_nota_credito(clase):
            ajuste -= saldo_propio
        elif es_nota_debito(clase):
            ajuste += saldo_propio
    return ajuste


def monto_nota_para_tooltip(nota: Documento, related_attr: str) -> Decimal:
    clase = nota.tipo_de_documento.clase_documento
    row = cartera_row(nota, related_attr)
    if row is not None:
        if es_nota_credito(clase):
            stored = row.valor_notas_credito or ZERO
        else:
            stored = row.valor_notas_debito or ZERO
        saldo = row.saldo or ZERO
        if stored > 0:
            return stored
        if saldo > 0:
            return saldo
    return abs(Decimal(str(nota.tot_gran_total or 0)))


def payload_notas(
    notas: Sequence[Documento], related_attr: str
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for nota in notas:
        clase = nota.tipo_de_documento.clase_documento
        if not es_nota(clase):
            continue
        valor = monto_nota_para_tooltip(nota, related_attr)
        if valor <= 0:
            continue
        out.append(
            {
                "tipo": "nota_credito" if es_nota_credito(clase) else "nota_debito",
                "prefijo": nota.prefijo,
                "numero_documento": nota.numero_documento,
                "valor": valor,
            }
        )
    return out


def notas_hijas_por_origen(
    origen_ids: Sequence[int],
    related_attr: str,
    *,
    fecha_hasta: Optional[date] = None,
) -> Dict[int, List[Documento]]:
    if not origen_ids:
        return {}
    qs = Documento.objects.filter(
        factura_origen_id__in=origen_ids,
        anulado=False,
    ).select_related("tipo_de_documento", related_attr)
    if fecha_hasta is not None:
        qs = qs.filter(fecha__lte=fecha_hasta)
    agrupado: Dict[int, List[Documento]] = {}
    for nota in qs:
        if not es_nota(nota.tipo_de_documento.clase_documento):
            continue
        agrupado.setdefault(nota.factura_origen_id, []).append(nota)
    return agrupado
