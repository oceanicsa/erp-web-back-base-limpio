"""Resolución de documentos para anulación sin pedir id interno."""

from __future__ import annotations

import re
from typing import Any

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.fk_resolver_service import es_fk_numerica
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.tipo_documento import TipoDocumento

_REF_DOC = re.compile(r"^\s*([A-Za-z0-9]+)\s*-\s*(\d+)\s*$")


def _tipo_documento_id(valor: Any) -> int | None:
    if valor in (None, ""):
        return None
    if es_fk_numerica(valor):
        pk = int(str(valor).strip())
        if TipoDocumento.objects.filter(pk=pk, activo=True).exists():
            return pk
        return None
    codigo = str(valor).strip()
    tipo = (
        TipoDocumento.objects.filter(codigo__iexact=codigo, activo=True).first()
        or TipoDocumento.objects.filter(
            descripcion__icontains=codigo, activo=True
        ).first()
    )
    return tipo.id if tipo else None


def resolver_documento_id_anulacion(argumentos: dict[str, Any]) -> int:
    """
    Resuelve el documento a anular.

    Acepta documento_id o referencia humana (prefijo + número, p. ej. PRE-1523).
    """
    doc_id = argumentos.get("documento_id")
    if doc_id not in (None, "") and es_fk_numerica(doc_id):
        pk = int(str(doc_id).strip())
        if Documento.objects.filter(pk=pk, anulado=False).exists():
            return pk
        raise IaAccionNoEjecutableError(
            motivo="No encontré un documento activo con ese identificador."
        )

    prefijo = (argumentos.get("prefijo") or "").strip()
    numero = argumentos.get("numero_documento")
    referencia = (argumentos.get("referencia") or "").strip()

    if not prefijo and referencia:
        match = _REF_DOC.match(referencia)
        if match:
            prefijo = match.group(1)
            numero = match.group(2)
        else:
            raise IaAccionNoEjecutableError(
                motivo=(
                    "Indica la factura como prefijo y número (ej. PRE-1523) "
                    "o documento_id si lo conoces."
                )
            )

    if prefijo and numero not in (None, ""):
        try:
            num_int = int(str(numero).strip())
        except (TypeError, ValueError) as exc:
            raise IaAccionNoEjecutableError(
                motivo="El número de documento debe ser numérico."
            ) from exc
        qs = Documento.objects.filter(
            prefijo__iexact=prefijo,
            numero_documento=num_int,
            anulado=False,
        )
        tipo_id = _tipo_documento_id(argumentos.get("tipo_de_documento"))
        if tipo_id:
            qs = qs.filter(tipo_de_documento_id=tipo_id)
        matches = list(qs.order_by("-id")[:6])
        if not matches:
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"No encontré documento «{prefijo}-{num_int}» sin anular."
                )
            )
        if len(matches) > 1:
            opciones = ", ".join(
                f"id {d.id} ({d.fecha})" for d in matches[:5]
            )
            raise IaAccionNoEjecutableError(
                motivo=(
                    f"Hay varios documentos «{prefijo}-{num_int}»: {opciones}. "
                    "Indica tipo_de_documento (código factura venta) o el id."
                )
            )
        return matches[0].id

    raise IaAccionNoEjecutableError(
        motivo=(
            "Para anular, indica referencia (PRE-1523), prefijo + "
            "numero_documento, o documento_id."
        )
    )
