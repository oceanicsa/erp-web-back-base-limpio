"""
Helpers del paso «¿Manejas domicilio?» del wizard de parametrización inicial.

Aplica `cab_req_domicilio` en tipos de documento de Factura Venta.
"""

from __future__ import annotations

from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_cab_req_helpers import (
    aplicar_cab_req_campo_tipos,
    listar_tipos_documento_cab_req,
)

CONFIG_EMPRESA_MANEJA_DOMICILIO = "empresa_maneja_domicilio"
CAMPO_CAB_REQ_DOMICILIO = "cab_req_domicilio"


def listar_tipos_documento_domicilio(db_alias: str) -> list[dict[str, Any]]:
    return listar_tipos_documento_cab_req(db_alias, CAMPO_CAB_REQ_DOMICILIO)


def aplicar_cab_req_domicilio_tipos(
    db_alias: str, *, maneja_domicilio: bool
) -> list[dict[str, Any]]:
    """
    Sí → cab_req_domicilio = Sí opcional (2).
    No → cab_req_domicilio = No (0).
    """
    return aplicar_cab_req_campo_tipos(
        db_alias, campo=CAMPO_CAB_REQ_DOMICILIO, maneja=maneja_domicilio
    )


def obtener_estado_maneja_domicilio(db_alias: str) -> bool | None:
    return ConfiguracionGeneral.get_bool_or_none(
        CONFIG_EMPRESA_MANEJA_DOMICILIO,
        using_db=db_alias,
    )
