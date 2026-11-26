"""
Firma HMAC-SHA256 para API sistext Oceanic (X-OC-Firma / X-OC-Firma2).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

# Orden de claves alineado a pasarela Oceanic (sistext FV).
_ORDEN_CABECERA_FV: tuple[str, ...] = (
    "fecha",
    "pagos",
    "numero",
    "origen",
    "prefijo",
    "tercero",
    "info_json",
    "forma_de_pago",
    "observaciones",
    "tipo_documento",
    "documento_items",
    "patron_contable",
    "codigo_documento",
    "vendedor_codigo",
    "valor_flete",
    "cufe",
    "nota_credito_info",
    "fact_proveedor",
    "doc_proveedor",
)
_ORDEN_PAGO: tuple[str, ...] = ("valor", "forma_pago_externo", "observaciones")
_ORDEN_ITEM: tuple[str, ...] = (
    "cantidad",
    "bodega_externa",
    "codigo_externo",
    "porcentaje_iva",
    "precio_unitario",
    "porcentaje_descuento",
    "observaciones",
    "centro_costo_externo",
)


def _entero_si_aplica(valor: Any) -> Any:
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, dict):
        return {k: _entero_si_aplica(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_entero_si_aplica(v) for v in valor]
    return valor


def _ordenar_dict(claves: tuple[str, ...], data: dict[str, Any]) -> dict[str, Any]:
    ordenado: dict[str, Any] = {}
    vistos: set[str] = set()
    for clave in claves:
        if clave in data:
            ordenado[clave] = data[clave]
            vistos.add(clave)
    for clave, valor in data.items():
        if clave not in vistos:
            ordenado[clave] = valor
    return ordenado


def _preparar_documento_sistext(doc: dict[str, Any]) -> dict[str, Any]:
    normalizado = _entero_si_aplica(doc)
    tipo = str(normalizado.get("tipo_documento") or "").strip().lower()
    pagos = normalizado.get("pagos")
    if isinstance(pagos, list):
        normalizado["pagos"] = [
            _ordenar_dict(_ORDEN_PAGO, p) if isinstance(p, dict) else p for p in pagos
        ]
    items = normalizado.get("documento_items")
    if isinstance(items, list):
        normalizado["documento_items"] = [
            _ordenar_dict(_ORDEN_ITEM, it) if isinstance(it, dict) else it
            for it in items
        ]
    if tipo == "fv":
        return _ordenar_dict(_ORDEN_CABECERA_FV, normalizado)
    return normalizado


def digesto_cuerpo_firma(body: str | bytes) -> str:
    """
    SHA-256 hex del material firmado (mismo bytes que HMAC).
    """
    if isinstance(body, str):
        material = body.encode("utf-8")
    else:
        material = body
    return hashlib.sha256(material).hexdigest()


def serializar_documentos_sistext(documentos: list[Any]) -> bytes:
    """JSON compacto UTF-8 — mismos bytes para firmar (X-OC-Firma) y para el POST.

    No hay compresión gzip; Oceanic valida HMAC sobre el body HTTP tal cual.
    """
    preparados = [
        _preparar_documento_sistext(doc) if isinstance(doc, dict) else doc
        for doc in documentos
    ]
    return json.dumps(
        preparados,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def generar_firma_oc(body: str | bytes, client_secret: str) -> str:
    if isinstance(body, str):
        body_bytes = body.encode("utf-8")
    else:
        body_bytes = body
    secreto = (client_secret or "").strip()
    signature = hmac.new(
        secreto.encode("utf-8"),
        body_bytes,
        hashlib.sha256,
    ).digest()
    return base64.b64encode(signature).decode("utf-8")


def preparar_post_sistext(
    nit_empresa: str,
    documentos: list[Any],
    client_secret: str,
) -> tuple[bytes, dict[str, str]]:
    """
    Serializa, firma y arma headers en un solo paso (evita divergencia body/firma).
    """
    body_bytes = serializar_documentos_sistext(documentos)
    nit = (nit_empresa or "").strip()
    headers = generar_headers_post(nit, body_bytes, client_secret)
    return body_bytes, headers


def generar_headers_post(
    nit_empresa: str, body: str | bytes, client_secret: str
) -> dict[str, str]:
    nit = (nit_empresa or "").strip()
    return {
        "X-OC-Empresa": nit,
        "X-OC-Firma": generar_firma_oc(body, client_secret),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def generar_headers_get(nit_empresa: str, client_secret: str) -> dict[str, str]:
    nit = (nit_empresa or "").strip()
    return {
        "X-OC-Empresa": nit,
        "X-OC-Firma2": generar_firma_oc(nit.encode("utf-8"), client_secret),
        "Accept": "application/json",
    }
