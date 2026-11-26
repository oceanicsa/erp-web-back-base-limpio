"""Resolución de referencias legibles en eventos de cola contabilidad."""

from __future__ import annotations

from ewoa.contabilidad.constants.eventos_contabilidad import (
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

AYUDA_FILTROS_EVENTO_COLA = {
    "referencia_id": {
        "etiqueta": "Número de documento",
        "ayuda": (
            "Ingrese el número visible del documento o recibo (por ejemplo 12345). "
            "No es necesario conocer el identificador interno del sistema."
        ),
        "parametros": ["referencia_id", "numero_referencia"],
    },
    "numero_referencia": {
        "etiqueta": "Número de documento",
        "ayuda": (
            "Alias de referencia_id. Busca por número de factura, recibo CxC/CxP o recibo POS."
        ),
        "parametros": ["numero_referencia", "referencia_id"],
    },
    "prefijo": {
        "etiqueta": "Prefijo",
        "ayuda": (
            "Opcional. Acota la búsqueda de documentos de inventario cuando varios "
            "comparten el mismo número."
        ),
        "parametros": ["prefijo"],
    },
    "correlation_id": {
        "etiqueta": "Código de seguimiento",
        "ayuda": (
            "Identificador técnico generado automáticamente al encolar la contabilización "
            "(por ejemplo inv-doc-123-cerrar). Sirve para soporte y trazabilidad; "
            "puede pegar el valor completo o una parte del texto."
        ),
        "parametros": ["correlation_id"],
    },
}


def referencia_display(*, origen: str, referencia_id: int | None) -> str:
    if referencia_id is None:
        return ""

    origen = (origen or "").strip()
    if origen == ORIGEN_INVENTORY:
        doc = (
            Documento.objects.filter(pk=referencia_id)
            .select_related("tipo_de_documento")
            .only("prefijo", "numero_documento", "tipo_de_documento__codigo")
            .first()
        )
        if doc is None:
            return f"Documento {referencia_id}"
        return f"{doc.tipo_de_documento.codigo} {doc.prefijo}-{doc.numero_documento}"
    if origen == ORIGEN_CXC:
        recibo = (
            ReciboCaja.objects.filter(pk=referencia_id)
            .only("numero_recibo", "tipo_documento_recibo")
            .first()
        )
        if recibo is None:
            return f"Recibo CxC {referencia_id}"
        return f"Recibo CxC {recibo.tipo_documento_recibo} {recibo.numero_recibo}"
    if origen == ORIGEN_CXP:
        egreso = (
            EgresoPago.objects.filter(pk=referencia_id)
            .only("numero_egreso", "tipo_documento_egreso")
            .first()
        )
        if egreso is None:
            return f"Egreso CxP {referencia_id}"
        tipo = (
            "comprobante_egreso"
            if int(egreso.tipo_documento_egreso or 0) == 1
            else "nota_credito"
        )
        return f"Egreso CxP {tipo} {egreso.numero_egreso}"
    if origen == ORIGEN_POS:
        recibo_ing = (
            PosReciboIngreso.objects.filter(pk=referencia_id).only("numero").first()
        )
        if recibo_ing is not None:
            return f"Recibo POS ingreso {recibo_ing.numero}"
        recibo_egr = (
            PosReciboEgreso.objects.filter(pk=referencia_id).only("numero").first()
        )
        if recibo_egr is not None:
            return f"Recibo POS egreso {recibo_egr.numero}"
        return f"Recibo POS {referencia_id}"
    return str(referencia_id)


def resolver_referencia_ids_por_valor(
    valor,
    *,
    origen: str | None = None,
    prefijo: str | None = None,
) -> list[int]:
    """
    Resuelve IDs internos a partir del número visible del documento o del ID directo.

    Se usa en el listado de eventos en cola para que el usuario filtre por número
    de documento sin conocer el identificador interno.
    """
    texto = str(valor or "").strip()
    if not texto:
        return []

    ids: set[int] = set()
    try:
        ids.add(int(texto))
    except (TypeError, ValueError):
        pass

    origen_norm = (origen or "").strip()
    prefijo_norm = (prefijo or "").strip()

    if origen_norm in ("", ORIGEN_INVENTORY):
        ids.update(_ids_documentos_inventario(texto, prefijo=prefijo_norm))
    if origen_norm in ("", ORIGEN_CXC):
        ids.update(_ids_recibos_cxc(texto))
    if origen_norm in ("", ORIGEN_CXP):
        ids.update(_ids_egresos_cxp(texto))
    if origen_norm in ("", ORIGEN_POS):
        ids.update(_ids_recibos_pos(texto))

    return sorted(ids)


def _ids_documentos_inventario(valor: str, *, prefijo: str = "") -> set[int]:
    if not valor.isdigit():
        return set()
    qs = Documento.objects.filter(numero_documento=int(valor))
    if prefijo:
        qs = qs.filter(prefijo=prefijo)
    return set(qs.values_list("pk", flat=True))


def _ids_recibos_cxc(valor: str) -> set[int]:
    if not valor.isdigit():
        return set()
    return set(
        ReciboCaja.objects.filter(numero_recibo=int(valor)).values_list("pk", flat=True)
    )


def _ids_egresos_cxp(valor: str) -> set[int]:
    if not valor.isdigit():
        return set()
    return set(
        EgresoPago.objects.filter(numero_egreso=int(valor)).values_list("pk", flat=True)
    )


def _ids_recibos_pos(valor: str) -> set[int]:
    if not valor.isdigit():
        return set()
    numero = int(valor)
    ids = set(
        PosReciboIngreso.objects.filter(numero=numero).values_list("pk", flat=True)
    )
    ids.update(
        PosReciboEgreso.objects.filter(numero=numero).values_list("pk", flat=True)
    )
    return ids
