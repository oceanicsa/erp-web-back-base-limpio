"""Aplica flags cab_req_* en tipos Factura Venta del wizard de parametrización."""

from __future__ import annotations

from typing import Any

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumento,
)

CLASES_DOCUMENTO_FACTURA_VENTA = (TipoDocumentoConstants.CLASE_FACTURA_VENTA,)


def serializar_tipo_documento_cab_req(
    tipo: TipoDocumento, campo: str
) -> dict[str, Any]:
    return {
        "id": tipo.id,
        "codigo": tipo.codigo,
        "descripcion": tipo.descripcion,
        "clase_documento": tipo.clase_documento,
        campo: getattr(tipo, campo),
    }


def listar_tipos_documento_cab_req(db_alias: str, campo: str) -> list[dict[str, Any]]:
    tipos = (
        TipoDocumento.objects.using(db_alias)
        .filter(clase_documento__in=CLASES_DOCUMENTO_FACTURA_VENTA)
        .order_by("codigo")
    )
    return [serializar_tipo_documento_cab_req(t, campo) for t in tipos]


def aplicar_cab_req_campo_tipos(
    db_alias: str, *, campo: str, maneja: bool
) -> list[dict[str, Any]]:
    """
    Sí → campo = Sí opcional (2).
    No → campo = No (0).
    """
    valor = (
        CabReqTipoDocumentoChoices.SI_OPCIONAL
        if maneja
        else CabReqTipoDocumentoChoices.NO
    )
    actualizados: list[dict[str, Any]] = []
    tipos = TipoDocumento.objects.using(db_alias).filter(
        clase_documento__in=CLASES_DOCUMENTO_FACTURA_VENTA
    )
    for tipo in tipos:
        if getattr(tipo, campo) == valor:
            continue
        setattr(tipo, campo, valor)
        tipo.save(update_fields=[campo, "updated_at"])
        actualizados.append(serializar_tipo_documento_cab_req(tipo, campo))
    return actualizados
