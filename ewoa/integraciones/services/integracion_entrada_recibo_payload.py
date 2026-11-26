"""Recibos de caja (entrada): mismo contrato que POST /api/cxc/recibos/.

Alias legacy para integradores sistext.
"""

from __future__ import annotations

from typing import Any

from ewoa.cxc.models.banco_caja import CuentaBancariaCaja
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.integracion_entrada_documento_payload import (
    resolver_tercero_documento_entrada,
    resolver_tipo_documento_id,
)
from ewoa.inventory.models.documentos import Documento

_CUENTA_ID_KEYS = (
    "cuenta_bancaria_caja",
    "cuenta_bancaria",
    "cuenta_bancaria_id",
    "cuenta",
)
_VALOR_KEYS = ("valor_recibido", "valor", "monto", "importe")


def normalizar_payload_recibo_entrada(
    raw: dict[str, Any],
    *,
    db_alias: str,
) -> dict[str, Any]:
    payload = dict(raw)
    tercero_id = resolver_tercero_documento_entrada(payload, db_alias=db_alias)
    if tercero_id is not None:
        payload["tercero"] = tercero_id

    cuentas_raw = (
        payload.get("valor_cuenta_bancaria")
        or payload.get("cuentas_bancarias")
        or payload.get("cuentas")
    )
    if cuentas_raw is not None:
        payload["valor_cuenta_bancaria"] = _normalizar_cuentas(
            cuentas_raw,
            db_alias=db_alias,
        )

    facturas_raw = payload.get("facturas_pagadas")
    if facturas_raw is None and payload.get("facturas") is not None:
        facturas_raw = payload.get("facturas")
    if facturas_raw is not None:
        payload["facturas_pagadas"] = _normalizar_facturas(
            facturas_raw,
            db_alias=db_alias,
            tercero_id=tercero_id,
        )

    for clave in ("cuentas_bancarias", "cuentas", "facturas"):
        payload.pop(clave, None)
    payload.pop("tercero_identificacion", None)
    payload.pop("tercero_nit", None)
    return payload


def _resolver_cuenta_bancaria_caja_id(valor: Any, *, db_alias: str) -> int:
    if valor in (None, ""):
        raise IntegracionNegocioError(
            "Falta cuenta bancaria en el detalle del recibo",
            code="INTEGRACION_RECIBO_CAJA",
        )
    texto = str(valor).strip()
    qs = CuentaBancariaCaja.objects.using(db_alias).filter(activo=True)
    try:
        pk = int(texto)
    except (TypeError, ValueError):
        pk = None
    if pk is not None:
        cuenta = qs.filter(pk=pk).first()
        if cuenta is not None:
            return int(cuenta.id)
    cuenta = qs.filter(numero_cuenta=texto).first()
    if cuenta is not None:
        return int(cuenta.id)
    ejemplos = list(
        CuentaBancariaCaja.objects.using(db_alias)
        .filter(activo=True)
        .order_by("id")
        .values_list("id", "numero_cuenta")[:5]
    )
    hint = ", ".join(f"id={i} número={n}" for i, n in ejemplos) if ejemplos else ""
    raise IntegracionNegocioError(
        (
            f"Cuenta bancaria no existe o está inactiva "
            f"(valor enviado: {texto}). "
            "Use cuenta_bancaria_caja con el id interno del ERP o el "
            f"número de cuenta exacto (no código PUC). "
            f"Cuentas activas en el tenant: {hint or '(ninguna)'}."
        ),
        code="INTEGRACION_RECIBO_CAJA",
    )


def _normalizar_cuentas(  # pylint: disable=too-many-branches
    raw: Any,
    *,
    db_alias: str,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise IntegracionNegocioError(
            "valor_cuenta_bancaria debe ser una lista",
            code="INTEGRACION_RECIBO_CAJA",
        )
    out: list[dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            raise IntegracionNegocioError(
                "Cada detalle de cobro debe ser un objeto",
                code="INTEGRACION_RECIBO_CAJA",
            )
        fila = dict(row)
        cuenta_id = None
        for key in _CUENTA_ID_KEYS:
            if fila.get(key) not in (None, ""):
                cuenta_id = fila.get(key)
                break
        if cuenta_id is not None:
            fila["cuenta_bancaria_caja"] = _resolver_cuenta_bancaria_caja_id(
                cuenta_id,
                db_alias=db_alias,
            )
        valor = None
        for key in _VALOR_KEYS:
            if fila.get(key) not in (None, ""):
                valor = fila.get(key)
                break
        if valor is not None:
            fila["valor_recibido"] = valor
        for key in _CUENTA_ID_KEYS:
            if key != "cuenta_bancaria_caja":
                fila.pop(key, None)
        for key in _VALOR_KEYS:
            if key != "valor_recibido":
                fila.pop(key, None)
        out.append(fila)
    return out


def _parse_prefijo_numero_texto(valor: str) -> tuple[str | None, int | None]:
    texto = str(valor).strip()
    if "-" in texto:
        pref, num = texto.split("-", 1)
        pref = pref.strip()
        num = num.strip()
        if num.isdigit():
            return pref or None, int(num)
    if texto.isdigit():
        return None, int(texto)
    return None, None


def _resolver_documento_cxc_en_fila(  # pylint: disable=too-many-branches
    row: dict[str, Any],
    *,
    db_alias: str,
    tercero_id: int | None,
) -> int:
    """
    Devuelve id de DocumentoCxc para el campo factura del recibo.
    """
    if isinstance(row.get("factura"), dict):
        ref = row["factura"]
        row = {**row, **ref}
    cxc = None
    leg = row.get("factura")
    if leg not in (None, "") and isinstance(leg, int):
        cxc = DocumentoCxc.objects.using(db_alias).filter(pk=leg).first()
        if cxc is not None:
            return int(cxc.id)
    if leg not in (None, "") and isinstance(leg, str) and leg.strip().isdigit():
        pk = int(leg.strip())
        cxc = DocumentoCxc.objects.using(db_alias).filter(pk=pk).first()
        if cxc is not None:
            return int(cxc.id)

    prefijo = row.get("prefijo") or row.get("factura_prefijo")
    numero = (
        row.get("numero_documento") or row.get("numero") or row.get("factura_numero")
    )
    tipo_raw = (
        row.get("tipo_documento")
        or row.get("tipo_de_documento")
        or row.get("factura_tipo")
    )
    if leg not in (None, "") and not isinstance(leg, dict):
        if isinstance(leg, str):
            p, n = _parse_prefijo_numero_texto(leg)
            if n is not None:
                numero = n
                if p:
                    prefijo = p
        elif isinstance(leg, int) and cxc is None:
            numero = leg

    if numero is None and row.get("documento") not in (None, ""):
        doc_id = int(row["documento"])
        cxc = DocumentoCxc.objects.using(db_alias).filter(documento_id=doc_id).first()
        if cxc is not None:
            return int(cxc.id)
        doc = Documento.objects.using(db_alias).filter(pk=doc_id, anulado=False).first()
        if doc is None:
            raise IntegracionNegocioError(
                f"Documento id={doc_id} no existe en inventario",
                code="INTEGRACION_RECIBO_CAJA",
            )
        cxc = DocumentoCxc.objects.using(db_alias).filter(documento_id=doc.id).first()
        if cxc is None:
            raise IntegracionNegocioError(
                f"El documento {doc_id} no tiene cartera CxC",
                code="INTEGRACION_RECIBO_CAJA",
            )
        return int(cxc.id)

    if numero is None:
        raise IntegracionNegocioError(
            (
                "Falta referencia de factura en facturas_pagadas. Use "
                "numero_documento (+ prefijo, tipo_documento), "
                'factura "01-99001", o id DocumentoCxc.'
            ),
            code="INTEGRACION_RECIBO_CAJA",
        )

    qs = Documento.objects.using(db_alias).filter(
        anulado=False,
        numero_documento=int(numero),
    )
    if prefijo not in (None, ""):
        qs = qs.filter(prefijo=str(prefijo).strip())
    if tipo_raw not in (None, ""):
        tipo_id = resolver_tipo_documento_id(
            {"tipo_de_documento": tipo_raw},
            db_alias=db_alias,
        )
        qs = qs.filter(tipo_de_documento_id=tipo_id)
    if tercero_id is not None:
        qs = qs.filter(tercero_id=tercero_id)
    total = qs.count()
    if total == 0:
        raise IntegracionNegocioError(
            (
                f"No hay factura con número {numero}"
                f"{f' prefijo {prefijo}' if prefijo else ''} "
                f"para el tercero del recibo"
            ),
            code="INTEGRACION_RECIBO_CAJA",
        )
    if total > 1:
        raise IntegracionNegocioError(
            (
                f"Hay varias facturas con número {numero}; "
                "indique prefijo y/o tipo_documento (ej. FEP)."
            ),
            code="INTEGRACION_RECIBO_CAJA",
        )
    documento = qs.get()
    cxc = DocumentoCxc.objects.using(db_alias).filter(documento_id=documento.id).first()
    if cxc is None:
        raise IntegracionNegocioError(
            (
                f"El documento {documento.prefijo}-{documento.numero_documento} "
                "no está en cartera CxC"
            ),
            code="INTEGRACION_RECIBO_CAJA",
        )
    return int(cxc.id)


def _normalizar_facturas(
    raw: Any,
    *,
    db_alias: str,
    tercero_id: int | None,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise IntegracionNegocioError(
            "facturas_pagadas debe ser una lista",
            code="INTEGRACION_RECIBO_CAJA",
        )
    out: list[dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            raise IntegracionNegocioError(
                "Cada factura pagada debe ser un objeto",
                code="INTEGRACION_RECIBO_CAJA",
            )
        fila = dict(row)
        cxc_id = _resolver_documento_cxc_en_fila(
            fila,
            db_alias=db_alias,
            tercero_id=tercero_id,
        )
        fila["factura"] = cxc_id
        for clave in (
            "prefijo",
            "factura_prefijo",
            "numero",
            "numero_documento",
            "factura_numero",
            "tipo_documento",
            "tipo_de_documento",
            "factura_tipo",
            "documento",
        ):
            fila.pop(clave, None)
        out.append(fila)
    return out
