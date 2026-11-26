"""
Body de terceros: mismo contrato que POST /api/general/tercero/
(TerceroCreateSerializer).
"""

from __future__ import annotations

from typing import Any

from ewoa.common.models.tercero import TipoDeIdentificacion

_CLAVES_API = frozenset(
    {
        "primerNombre",
        "docType",
        "esCliente",
        "esProveedor",
        "naturalezaJuridica",
        "segundoApellido",
        "segundoNombre",
        "emailFe",
        "actividadEconomica",
    }
)


def es_payload_api_tercero(raw: dict[str, Any]) -> bool:
    if any(clave in raw for clave in _CLAVES_API):
        return True
    return "nit" in raw and ("esCliente" in raw or "esProveedor" in raw)


def normalizar_payload_tercero_entrada(  # pylint: disable=too-many-branches
    raw: dict[str, Any],
    *,
    db_alias: str,
) -> dict[str, Any]:
    if es_payload_api_tercero(raw):
        payload = dict(raw)
        nit = str(payload.get("nit") or payload.get("identificacion") or "").strip()
        if nit:
            payload["nit"] = nit
        if not payload.get("primerNombre") and payload.get("nombre"):
            payload["primerNombre"] = str(payload["nombre"])[:100]
        if not payload.get("primerNombre") and payload.get("primer_nombre"):
            payload["primerNombre"] = str(payload["primer_nombre"])[:100]
        if not payload.get("apellido") and payload.get("primer_apellido"):
            payload["apellido"] = str(payload["primer_apellido"])[:100]
        return payload

    nit = str(raw.get("identificacion") or raw.get("nit") or "").strip()
    payload: dict[str, Any] = {"nit": nit}

    tipo_id = raw.get("tipo_identificacion") or raw.get("docType")
    if tipo_id is not None:
        payload["docType"] = int(tipo_id)
    else:
        tipo = TipoDeIdentificacion.objects.using(db_alias).order_by("id").first()
        if tipo is not None:
            payload["docType"] = tipo.id

    if raw.get("nombre") is not None or raw.get("primer_nombre") is not None:
        payload["primerNombre"] = str(
            raw.get("nombre") or raw.get("primer_nombre") or ""
        )[:100]
    if raw.get("segundo_nombre") is not None:
        payload["segundoNombre"] = str(raw["segundo_nombre"])[:100]
    if raw.get("apellido") is not None or raw.get("primer_apellido") is not None:
        payload["apellido"] = str(
            raw.get("apellido") or raw.get("primer_apellido") or ""
        )[:100]
    if raw.get("segundo_apellido") is not None:
        payload["segundoApellido"] = str(raw["segundo_apellido"])[:100]
    if raw.get("descripcion") is not None:
        payload["descripcion"] = str(raw["descripcion"])[:250]
    if "es_cliente" in raw:
        payload["esCliente"] = bool(raw.get("es_cliente"))
    if "es_proveedor" in raw:
        payload["esProveedor"] = bool(raw.get("es_proveedor"))
    if raw.get("direccion"):
        payload["direccion"] = str(raw["direccion"])[:200]
    if raw.get("email"):
        payload["email"] = raw["email"]
    if raw.get("telefono"):
        payload["telefono"] = str(raw["telefono"])[:50]
    if raw.get("naturaleza_juridica"):
        payload["naturalezaJuridica"] = raw["naturaleza_juridica"]

    return payload
