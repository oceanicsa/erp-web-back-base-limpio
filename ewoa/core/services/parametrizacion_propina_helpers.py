"""
Helpers del paso «¿Manejas propina?» del wizard de parametrización inicial.

Aplica `cab_req_propina` en tipos de documento de Factura Venta (POS / Facturación).
"""

from __future__ import annotations

from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumento,
)

CONFIG_EMPRESA_MANEJA_PROPINA = "empresa_maneja_propina"

CLASES_DOCUMENTO_PROPINA = (TipoDocumentoConstants.CLASE_FACTURA_VENTA,)


def _serializar_tipo_documento(tipo: TipoDocumento) -> dict[str, Any]:
    return {
        "id": tipo.id,
        "codigo": tipo.codigo,
        "descripcion": tipo.descripcion,
        "clase_documento": tipo.clase_documento,
        "cab_req_propina": tipo.cab_req_propina,
    }


def listar_tipos_documento_propina(db_alias: str) -> list[dict[str, Any]]:
    tipos = (
        TipoDocumento.objects.using(db_alias)
        .filter(clase_documento__in=CLASES_DOCUMENTO_PROPINA)
        .order_by("codigo")
    )
    return [_serializar_tipo_documento(t) for t in tipos]


def aplicar_cab_req_propina_tipos(
    db_alias: str, *, maneja_propina: bool
) -> list[dict[str, Any]]:
    """
    Sí → cab_req_propina = Sí opcional (2).
    No → cab_req_propina = No (0).
    """
    valor = (
        CabReqTipoDocumentoChoices.SI_OPCIONAL
        if maneja_propina
        else CabReqTipoDocumentoChoices.NO
    )
    actualizados: list[dict[str, Any]] = []
    tipos = TipoDocumento.objects.using(db_alias).filter(
        clase_documento__in=CLASES_DOCUMENTO_PROPINA
    )
    for tipo in tipos:
        if tipo.cab_req_propina == valor:
            continue
        tipo.cab_req_propina = valor
        tipo.save(update_fields=["cab_req_propina", "updated_at"])
        actualizados.append(_serializar_tipo_documento(tipo))
    return actualizados


def obtener_estado_maneja_propina(db_alias: str) -> bool | None:
    return ConfiguracionGeneral.get_bool_or_none(
        CONFIG_EMPRESA_MANEJA_PROPINA,
        using_db=db_alias,
    )
