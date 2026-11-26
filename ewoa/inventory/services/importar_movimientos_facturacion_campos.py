"""
Plantilla Excel dinámica — importación movimientos de facturación.

Columnas globales de importación + cabecera/detalle según configuración del tipo.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, List, Set

from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumento,
)

# --- Llaves internas (mapeo a create documento / ítem) ---
LLAVE_PREFIJO = "prefijo"
LLAVE_NUMERO = "numero"
LLAVE_FECHA = "fecha"
LLAVE_TERCERO_IDENTIFICACION = "tercero_identificacion"
LLAVE_FORMA_PAGO_DESCRIPCION = "forma_pago_descripcion"
LLAVE_DOCUMENTO_EXTERNO = "documento_externo"
LLAVE_VENDEDOR_NOMBRE = "vendedor_nombre"
LLAVE_DIRECCION_DESPACHO = "direccion_despacho"
LLAVE_OBSERVACIONES = "observaciones"
LLAVE_ORDEN_COMPRA = "orden_de_compra"
LLAVE_CONTRATO = "contrato_id"
LLAVE_PRODUCTO = "producto"
LLAVE_CANTIDAD = "cantidad"
LLAVE_PRECIO_COSTO = "precio_costo"
LLAVE_TARIFA_IVA = "tarifa_iva"
LLAVE_DESCUENTO_PORCENTAJE = "descuento_porcentaje"
LLAVE_OBSERVACION_ITEM = "observacion_item"

# Encabezados Excel (fila 1) → llave interna.
ALIAS_ENCABEZADO_A_LLAVE: Dict[str, str] = {
    "PREFIJO": LLAVE_PREFIJO,
    "NUMERO": LLAVE_NUMERO,
    "FECHA": LLAVE_FECHA,
    "NIT/TERCERO": LLAVE_TERCERO_IDENTIFICACION,
    "NIT TERCERO": LLAVE_TERCERO_IDENTIFICACION,
    "IDENTIFICACIÓN TERCERO": LLAVE_TERCERO_IDENTIFICACION,
    "IDENTIFICACION TERCERO": LLAVE_TERCERO_IDENTIFICACION,
    "FORMA_PAGO": LLAVE_FORMA_PAGO_DESCRIPCION,
    "FORMA PAGO": LLAVE_FORMA_PAGO_DESCRIPCION,
    "CÓDIGO FORMA DE PAGO": LLAVE_FORMA_PAGO_DESCRIPCION,
    "CODIGO FORMA DE PAGO": LLAVE_FORMA_PAGO_DESCRIPCION,
    "PRODUCTO": LLAVE_PRODUCTO,
    "CÓDIGO PRODUCTO": LLAVE_PRODUCTO,
    "CODIGO PRODUCTO": LLAVE_PRODUCTO,
    "CANTIDAD": LLAVE_CANTIDAD,
    "PRECIO/COSTO": LLAVE_PRECIO_COSTO,
    "PRECIO COSTO": LLAVE_PRECIO_COSTO,
    "PRECIO UNITARIO": LLAVE_PRECIO_COSTO,
    "COSTO UNITARIO": LLAVE_PRECIO_COSTO,
    "TARIFA_IVA": LLAVE_TARIFA_IVA,
    "TARIFA IVA": LLAVE_TARIFA_IVA,
    "DOCUMENTO EXTERNO": LLAVE_DOCUMENTO_EXTERNO,
    "DOCUMENTO_EXTERNO": LLAVE_DOCUMENTO_EXTERNO,
    "NOMBRE VENDEDOR": LLAVE_VENDEDOR_NOMBRE,
    "VENDEDOR": LLAVE_VENDEDOR_NOMBRE,
    "DIRECCIÓN DESPACHO": LLAVE_DIRECCION_DESPACHO,
    "DIRECCION DESPACHO": LLAVE_DIRECCION_DESPACHO,
    "OBSERVACIONES": LLAVE_OBSERVACIONES,
    "ORDEN DE COMPRA": LLAVE_ORDEN_COMPRA,
    "ORDEN_DE_COMPRA": LLAVE_ORDEN_COMPRA,
    "CONTRATO": LLAVE_CONTRATO,
    "DESCUENTO %": LLAVE_DESCUENTO_PORCENTAJE,
    "DESCUENTO PORCENTAJE": LLAVE_DESCUENTO_PORCENTAJE,
    "OBSERVACIÓN ÍTEM": LLAVE_OBSERVACION_ITEM,
    "OBSERVACION ITEM": LLAVE_OBSERVACION_ITEM,
}

# Facturación (flujos venta/compra + movimiento E/S); traslados se excluyen por naturaleza.
CLASES_IMPORTACION_V1 = (
    TipoDocumentoConstants.get_clases_flujo_ventas()
    + TipoDocumentoConstants.get_clases_flujo_compras()
    + [TipoDocumentoConstants.CLASE_MOVIMIENTO]
)

_LLAVES_ITEM_BASE: FrozenSet[str] = frozenset(
    {LLAVE_PRODUCTO, LLAVE_CANTIDAD, LLAVE_PRECIO_COSTO}
)


def _aplica_cabecera(valor: int) -> bool:
    return valor != CabReqTipoDocumentoChoices.NO


def _obligatorio_cabecera(valor: int) -> bool:
    return valor == CabReqTipoDocumentoChoices.SI_REQUERIDO


def forma_pago_es_obligatoria_en_plantilla(tipo_documento: TipoDocumento) -> bool:
    return tipo_documento.cab_req_forma_pago != CabReqFormaPagoChoices.NO


def llaves_item_para_tipo(tipo_documento: TipoDocumento) -> Set[str]:
    """Llaves de columnas que pertenecen a la línea de ítem (no cabecera)."""
    llaves: Set[str] = set(_LLAVES_ITEM_BASE)
    if _aplica_cabecera(tipo_documento.det_req_tarifa_iva):
        llaves.add(LLAVE_TARIFA_IVA)
    if _aplica_cabecera(tipo_documento.det_req_descuento_porcentaje):
        llaves.add(LLAVE_DESCUENTO_PORCENTAJE)
    if _aplica_cabecera(tipo_documento.det_req_observacion):
        llaves.add(LLAVE_OBSERVACION_ITEM)
    return llaves


def obtener_campos_plantilla_movimientos(
    tipo_documento: TipoDocumento,
) -> List[CampoDescripcionTipoImportar]:
    """Arma columnas según tipo: estructura importación + cab_req_* / det_req_*."""
    campos: List[CampoDescripcionTipoImportar] = [
        CampoDescripcionTipoImportar(
            llave=LLAVE_PREFIJO, titulo="PREFIJO", tipo=str, obligatorio=True
        ),
        CampoDescripcionTipoImportar(
            llave=LLAVE_NUMERO, titulo="NUMERO", tipo=int, obligatorio=True
        ),
        CampoDescripcionTipoImportar(
            llave=LLAVE_FECHA, titulo="FECHA", tipo=str, obligatorio=True
        ),
    ]

    if _aplica_cabecera(tipo_documento.cab_req_tercero):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_TERCERO_IDENTIFICACION,
                titulo="NIT/TERCERO",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.cab_req_tercero),
            )
        )

    if forma_pago_es_obligatoria_en_plantilla(tipo_documento):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_FORMA_PAGO_DESCRIPCION,
                titulo="FORMA_PAGO",
                tipo=str,
                obligatorio=True,
            )
        )
    else:
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_FORMA_PAGO_DESCRIPCION,
                titulo="FORMA_PAGO",
                tipo=str,
                obligatorio=False,
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_documento_externo):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOCUMENTO_EXTERNO,
                titulo="DOCUMENTO EXTERNO",
                tipo=str,
                obligatorio=_obligatorio_cabecera(
                    tipo_documento.cab_req_documento_externo
                ),
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_vendedor):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_VENDEDOR_NOMBRE,
                titulo="NOMBRE VENDEDOR",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.cab_req_vendedor),
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_dir_despacho):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_DIRECCION_DESPACHO,
                titulo="DIRECCIÓN DESPACHO",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.cab_req_dir_despacho),
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_orden_de_compra):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_ORDEN_COMPRA,
                titulo="ORDEN DE COMPRA",
                tipo=str,
                obligatorio=_obligatorio_cabecera(
                    tipo_documento.cab_req_orden_de_compra
                ),
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_contrato):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_CONTRATO,
                titulo="CONTRATO",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.cab_req_contrato),
            )
        )

    if _aplica_cabecera(tipo_documento.cab_req_observacion):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_OBSERVACIONES,
                titulo="OBSERVACIONES",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.cab_req_observacion),
            )
        )

    campos.extend(
        [
            CampoDescripcionTipoImportar(
                llave=LLAVE_PRODUCTO, titulo="PRODUCTO", tipo=str, obligatorio=True
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_CANTIDAD, titulo="CANTIDAD", tipo=float, obligatorio=True
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_PRECIO_COSTO,
                titulo="PRECIO/COSTO",
                tipo=float,
                obligatorio=False,
            ),
        ]
    )

    if _aplica_cabecera(tipo_documento.det_req_tarifa_iva):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_TARIFA_IVA,
                titulo="TARIFA_IVA",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.det_req_tarifa_iva),
            )
        )

    if _aplica_cabecera(tipo_documento.det_req_descuento_porcentaje):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_DESCUENTO_PORCENTAJE,
                titulo="DESCUENTO %",
                tipo=float,
                obligatorio=_obligatorio_cabecera(
                    tipo_documento.det_req_descuento_porcentaje
                ),
            )
        )

    if _aplica_cabecera(tipo_documento.det_req_observacion):
        campos.append(
            CampoDescripcionTipoImportar(
                llave=LLAVE_OBSERVACION_ITEM,
                titulo="OBSERVACIÓN ÍTEM",
                tipo=str,
                obligatorio=_obligatorio_cabecera(tipo_documento.det_req_observacion),
            )
        )

    return campos


_DEFAULTS_EJEMPLO_POR_LLAVE: Dict[str, Any] = {
    LLAVE_PREFIJO: "EJ",
    LLAVE_NUMERO: 900001,
    LLAVE_FECHA: "2026-01-15",
    LLAVE_TERCERO_IDENTIFICACION: "900000001",
    LLAVE_FORMA_PAGO_DESCRIPCION: "Contado",
    LLAVE_DOCUMENTO_EXTERNO: "OC-EJ-100",
    LLAVE_VENDEDOR_NOMBRE: "Vendedor Ejemplo",
    LLAVE_DIRECCION_DESPACHO: "Calle 1 # 2-3",
    LLAVE_OBSERVACIONES: "Documento de ejemplo (borrar antes de importar)",
    LLAVE_ORDEN_COMPRA: "OC-2026-001",
    LLAVE_CONTRATO: "CTR-EJ-01",
    LLAVE_PRODUCTO: "PROD-EJ-01",
    LLAVE_CANTIDAD: 1,
    LLAVE_PRECIO_COSTO: 10000,
    LLAVE_TARIFA_IVA: "19",
    LLAVE_DESCUENTO_PORCENTAJE: 0,
    LLAVE_OBSERVACION_ITEM: "Ítem de ejemplo",
}


def _fila_ejemplo_plantilla(
    campos: List[CampoDescripcionTipoImportar],
    overrides: Dict[str, Any],
) -> Dict[str, Any]:
    llaves = {c.llave for c in campos}
    fila: Dict[str, Any] = {}
    for llave in llaves:
        if llave in overrides:
            fila[llave] = overrides[llave]
        elif llave in _DEFAULTS_EJEMPLO_POR_LLAVE:
            fila[llave] = _DEFAULTS_EJEMPLO_POR_LLAVE[llave]
    return fila


def obtener_filas_ejemplo_plantilla_movimientos(
    _tipo_documento: TipoDocumento,
    campos: List[CampoDescripcionTipoImportar],
) -> List[Dict[str, Any]]:
    """Tres filas de ejemplo: doc 1 con dos ítems y doc 2 con un ítem."""
    cabecera_doc1 = {
        LLAVE_PREFIJO: "EJ",
        LLAVE_NUMERO: 900001,
        LLAVE_FECHA: "2026-01-15",
    }
    cabecera_doc2 = {
        LLAVE_PREFIJO: "EJ",
        LLAVE_NUMERO: 900002,
        LLAVE_FECHA: "2026-01-16",
    }
    return [
        _fila_ejemplo_plantilla(
            campos,
            {
                **cabecera_doc1,
                LLAVE_PRODUCTO: "PROD-EJ-01",
                LLAVE_CANTIDAD: 2,
                LLAVE_PRECIO_COSTO: 15000,
            },
        ),
        _fila_ejemplo_plantilla(
            campos,
            {
                **cabecera_doc1,
                LLAVE_PRODUCTO: "PROD-EJ-02",
                LLAVE_CANTIDAD: 1,
                LLAVE_PRECIO_COSTO: 8500,
            },
        ),
        _fila_ejemplo_plantilla(
            campos,
            {
                **cabecera_doc2,
                LLAVE_PRODUCTO: "PROD-EJ-03",
                LLAVE_CANTIDAD: 5,
                LLAVE_PRECIO_COSTO: 3200,
            },
        ),
    ]
