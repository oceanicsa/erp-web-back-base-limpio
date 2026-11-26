"""
Helpers del paso «¿Manejas bolsa?» del wizard de parametrización inicial.

Aplica `cab_req_inc_bolsa` en tipos de documento de Factura Venta.
"""

from __future__ import annotations

from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_cab_req_helpers import (
    aplicar_cab_req_campo_tipos,
    listar_tipos_documento_cab_req,
)

CONFIG_EMPRESA_MANEJA_BOLSA = "empresa_maneja_bolsa"
CAMPO_CAB_REQ_BOLSA = "cab_req_inc_bolsa"


def listar_tipos_documento_bolsa(db_alias: str) -> list[dict[str, Any]]:
    return listar_tipos_documento_cab_req(db_alias, CAMPO_CAB_REQ_BOLSA)


def aplicar_cab_req_bolsa_tipos(
    db_alias: str, *, maneja_bolsa: bool
) -> list[dict[str, Any]]:
    """
    Sí → cab_req_inc_bolsa = Sí opcional (2).
    No → cab_req_inc_bolsa = No (0).
    """
    return aplicar_cab_req_campo_tipos(
        db_alias, campo=CAMPO_CAB_REQ_BOLSA, maneja=maneja_bolsa
    )


def obtener_estado_maneja_bolsa(db_alias: str) -> bool | None:
    return ConfiguracionGeneral.get_bool_or_none(
        CONFIG_EMPRESA_MANEJA_BOLSA,
        using_db=db_alias,
    )
