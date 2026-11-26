"""
Plantillas de retenciones por grupo de producto (retefuente / reteICA).

Se sirven en /api/contabilidad/tipo-inventario-retencion-cuenta-contable/
Tabla: inp_tipo_inventario_retencion_cuenta_contable

Por defecto no se siembra nada: el cliente crea los grupos de producto y
parametriza las cuentas. Las plantillas de referencia quedan documentadas
en ``PLANTILLAS_RETENCION_TIPO_INVENTARIO_REFERENCIA`` por si se quiere
aplicar a mano en el futuro.

FC = Factura compra. FV = Factura venta.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ewoa.contabilidad.constants.tipo_inventario_cuenta_contable_defaults import (
    MATERIA_PRIMA_TIPO_INVENTARIO,
    MERCANCIA_TIPO_INVENTARIO,
    SERVICIO_TIPO_INVENTARIO,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


@dataclass(frozen=True)
class PlantillaRetencionTipoInventario:
    etiqueta: str
    tipo_inventario_datos: dict[str, Any]
    clase_documento: int
    cuenta_retefuente_declarante: str
    cuenta_retefuente_no_declarante: str
    cuenta_reteica_declarante: str | None = None
    cuenta_reteica_no_declarante: str | None = None


FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA

_CUENTAS_FV = {
    "cuenta_retefuente_declarante": "135515",
    "cuenta_retefuente_no_declarante": "135515",
    "cuenta_reteica_declarante": "135518",
    "cuenta_reteica_no_declarante": None,
}

# Seed vacío: retención por grupo la define el cliente (sin grupos por defecto).
PLANTILLAS_RETENCION_TIPO_INVENTARIO: tuple[PlantillaRetencionTipoInventario, ...] = ()

# Referencia histórica (no se aplica en poblar / provisioning).
PLANTILLAS_RETENCION_TIPO_INVENTARIO_REFERENCIA: tuple[
    PlantillaRetencionTipoInventario, ...
] = (
    PlantillaRetencionTipoInventario(
        etiqueta="Mercancía / FC",
        tipo_inventario_datos=MERCANCIA_TIPO_INVENTARIO,
        clase_documento=FC,
        cuenta_retefuente_declarante="23654001",
        cuenta_retefuente_no_declarante="23654001",
        cuenta_reteica_no_declarante="236801",
    ),
    PlantillaRetencionTipoInventario(
        etiqueta="Servicio / FC",
        tipo_inventario_datos=SERVICIO_TIPO_INVENTARIO,
        clase_documento=FC,
        cuenta_retefuente_declarante="23652501",
        cuenta_retefuente_no_declarante="23652502",
        cuenta_reteica_no_declarante="236801",
    ),
    PlantillaRetencionTipoInventario(
        etiqueta="Materia prima / FC",
        tipo_inventario_datos=MATERIA_PRIMA_TIPO_INVENTARIO,
        clase_documento=FC,
        cuenta_retefuente_declarante="23654001",
        cuenta_retefuente_no_declarante="23654001",
        cuenta_reteica_no_declarante="236801",
    ),
    PlantillaRetencionTipoInventario(
        etiqueta="Mercancía / FV",
        tipo_inventario_datos=MERCANCIA_TIPO_INVENTARIO,
        clase_documento=FV,
        **_CUENTAS_FV,
    ),
    PlantillaRetencionTipoInventario(
        etiqueta="Servicio / FV",
        tipo_inventario_datos=SERVICIO_TIPO_INVENTARIO,
        clase_documento=FV,
        **_CUENTAS_FV,
    ),
    PlantillaRetencionTipoInventario(
        etiqueta="Materia prima / FV",
        tipo_inventario_datos=MATERIA_PRIMA_TIPO_INVENTARIO,
        clase_documento=FV,
        **_CUENTAS_FV,
    ),
)
