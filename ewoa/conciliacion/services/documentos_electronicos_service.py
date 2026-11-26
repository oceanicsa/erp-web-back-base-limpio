"""
Servicio de Documentos Electrónicos para el Portal de Conciliación (HU-CDE-001).

Endpoint: GET /api/conciliacion/documentos-electronicos/
Parámetros: empresaId (info), fechaInicial, fechaFinal

Devuelve todos los documentos marcados como electrónicos en el período.
El parámetro `tiposDocumento` es ignorado; se traen TODOS los electrónicos.

Para Facturas de Compra (clase 4) se usa el campo `documento_externo`
como número de documento en lugar del consecutivo interno.

Estructura de cada registro:
    TipoDocumento  – Código de clase normalizado (FV, FC, NC, DS, …)
    numeroDocumento – Prefijo + consecutivo (o documento externo para FC)
    fecha           – YYYY-MM-DD
    nit             – NIT del tercero
    valorTotal      – float (tot_gran_total)
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from ewoa.conciliacion.utils.validacion import validar_rango_fechas_conciliacion
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento

logger = logging.getLogger(__name__)

# Mapa clase_documento → código corto para el portal
_CLASE_A_CODIGO: dict[int, str] = {
    TipoDocumentoConstants.CLASE_FACTURA_VENTA: "FV",
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: "NC",
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA: "ND",
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA: "FC",
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA: "NC FC",
    TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA: "ND FC",
    TipoDocumentoConstants.CLASE_DOC_SOPORTE: "DS",
    TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE: "NADS",
}

_CLASES_ELECTRONICAS = frozenset(_CLASE_A_CODIGO.keys())


def _prefijo_y_numero(doc: Documento) -> tuple[str, str]:
    """
    Retorna prefijo y número por separado según spec HU-CDE-001.

    Para Facturas de Compra (clase 4) el número es ``documento_externo``.
    """
    clase = getattr(doc.tipo_de_documento, "clase_documento", None)
    if clase == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
        doc_externo = (getattr(doc, "documento_externo", None) or "").strip()
        if doc_externo:
            return "", doc_externo

    prefijo = (getattr(doc, "prefijo", None) or "").strip()
    numero = str(getattr(doc, "numero_documento", None) or "").strip()
    return prefijo, numero


def _nit_tercero(doc: Documento) -> str:
    tercero = getattr(doc, "tercero", None)
    if not tercero:
        return ""
    nit = getattr(tercero, "identificacion", None) or ""
    return str(nit).strip()


def _valor_total(doc: Documento) -> float:
    """Mantiene float en el JSON; cuantiza a 2 decimales para evitar ruido."""
    val = getattr(doc, "tot_gran_total", None)
    try:
        dec = Decimal(str(val if val is not None else 0)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        return 0.0
    return float(dec)


def _tipo_documento_codigo(doc: Documento) -> str:
    clase = getattr(doc.tipo_de_documento, "clase_documento", None)
    return _CLASE_A_CODIGO.get(clase, str(clase or ""))


def consultar_documentos_electronicos(
    fecha_inicial_str: str | None,
    fecha_final_str: str | None,
) -> list[dict[str, Any]]:
    """
    Retorna todos los documentos electrónicos del período como lista de dicts.

    Se ignora `tiposDocumento`; se retornan todos los documentos cuyo
    ``tipo_de_documento.es_documento_electronico`` sea True y no estén anulados.
    """
    fecha_inicial, fecha_final = validar_rango_fechas_conciliacion(
        fecha_inicial_str, fecha_final_str
    )

    documentos = (
        Documento.objects.filter(
            anulado=False,
            fecha__range=(fecha_inicial, fecha_final),
            tipo_de_documento__es_documento_electronico=True,
            tipo_de_documento__clase_documento__in=_CLASES_ELECTRONICAS,
        )
        .select_related("tipo_de_documento", "tercero")
        .order_by("fecha", "id")
    )

    resultado = []
    for doc in documentos:
        prefijo, numero = _prefijo_y_numero(doc)
        resultado.append(
            {
                "TipoDocumento": _tipo_documento_codigo(doc),
                "prefijo": prefijo,
                "numeroDocumento": numero,
                "fecha": doc.fecha.isoformat() if doc.fecha else "",
                "nit": _nit_tercero(doc),
                "valorTotal": _valor_total(doc),
            }
        )

    logger.info(
        "Documentos electrónicos conciliación: %d docs entre %s y %s",
        len(resultado),
        fecha_inicial,
        fecha_final,
    )
    return resultado
