"""
Documentos de entrada: contrato REST (DocumentoSerializer + DocumentoItemSerializer) y
alias legacy sistext.
"""

from __future__ import annotations

import unicodedata
from decimal import Decimal
from typing import Any

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento

DOCUMENTO_EXTERNO_PREFIX = "SISTEXT-"
DEFAULT_TIPO_OPERACION_DIAN_ID = 5

_SISTEXT_A_CODIGO_TIPO = {
    "fv": "FV",
    "fep": "FEP",
    "nc": "NC",
    "ncv": "NCV",
    "rem": "REM",
    "fc": "FC",
}


def es_payload_api_documento(raw: dict[str, Any]) -> bool:
    if "tipo_de_documento" in raw or "numero_documento" in raw:
        return True
    if "items" in raw and (
        "tipo_documento" in raw or "numero" in raw or "numero_documento" in raw
    ):
        return True
    return False


def normalizar_payload_documento_entrada(raw: dict[str, Any]) -> dict[str, Any]:
    """
    Alias Postman/ERP: tipo_documento ↔ tipo_de_documento, numero ↔ numero_documento.
    """
    out = dict(raw)
    tipo = out.get("tipo_de_documento")
    if tipo in (None, "") and out.get("tipo_documento") not in (None, ""):
        out["tipo_de_documento"] = out["tipo_documento"]
    if out.get("tipo_documento") in (None, "") and tipo not in (None, ""):
        out["tipo_documento"] = tipo
    if out.get("numero_documento") is None and out.get("numero") is not None:
        out["numero_documento"] = out["numero"]
    if out.get("numero") is None and out.get("numero_documento") is not None:
        out["numero"] = out["numero_documento"]
    if out.get("documento_items") and not out.get("items"):
        out["items"] = out["documento_items"]
    return out


def documento_externo_ref(client_id: str, llave_idempotencia: str, indice: int) -> str:
    base = f"{DOCUMENTO_EXTERNO_PREFIX}{client_id}-{llave_idempotencia}"
    if indice:
        return f"{base}-{indice}"
    return base


def resolver_tipo_documento_id(raw: dict[str, Any], *, db_alias: str) -> int:
    tipo_raw = raw.get("tipo_de_documento")
    if tipo_raw in (None, ""):
        tipo_raw = raw.get("tipo_documento")
    if tipo_raw not in (None, ""):
        try:
            return int(tipo_raw)
        except (TypeError, ValueError) as exc:
            codigo = str(tipo_raw).strip().upper()
            tipo = (
                TipoDocumento.objects.using(db_alias)
                .filter(codigo__iexact=codigo, activo=True)
                .first()
            )
            if tipo is None:
                raise IntegracionNegocioError(
                    f"No existe tipo de documento activo con código {codigo}",
                    code="INTEGRACION_TIPO_DOC",
                ) from exc
            return int(tipo.id)
    clave = str(raw.get("tipo_documento") or "").strip().lower()
    codigo = _SISTEXT_A_CODIGO_TIPO.get(clave)
    if not codigo:
        codigo = str(raw["tipo_documento"]).strip().upper()
    tipo = (
        TipoDocumento.objects.using(db_alias)
        .filter(codigo__iexact=codigo, activo=True)
        .first()
    )
    if tipo is None:
        raise IntegracionNegocioError(
            f"No existe tipo de documento activo con código {codigo}",
            code="INTEGRACION_TIPO_DOC",
        )
    return int(tipo.id)


def _validar_tercero_id_en_tenant(tercero_id: int, *, db_alias: str) -> int:
    tercero = (
        Tercero.objects.using(db_alias)
        .filter(pk=tercero_id)
        .only("id", "activo")
        .first()
    )
    if tercero is None:
        raise IntegracionNegocioError(
            (
                f"Tercero id={tercero_id} no existe en esta empresa. "
                'Use {"tercero": {"nit": "..."}} o tercero_nit / '
                "tercero_identificacion."
            ),
            code="INTEGRACION_TERCERO",
        )
    if not tercero.activo:
        raise IntegracionNegocioError(
            f"Tercero id={tercero_id} está inactivo",
            code="INTEGRACION_TERCERO",
        )
    return int(tercero.id)


def resolver_tercero_id(raw: dict[str, Any], *, db_alias: str) -> int | None:
    tercero_raw = raw.get("tercero")
    if tercero_raw is None:
        return None
    if isinstance(tercero_raw, int):
        return _validar_tercero_id_en_tenant(tercero_raw, db_alias=db_alias)
    if isinstance(tercero_raw, str) and tercero_raw.isdigit():
        return _validar_tercero_id_en_tenant(int(tercero_raw), db_alias=db_alias)
    if isinstance(tercero_raw, dict):
        nit = tercero_raw.get("nit")
        if nit is None:
            return None
        tercero = (
            Tercero.objects.using(db_alias)
            .filter(identificacion=str(nit).strip())
            .first()
        )
        if tercero is None:
            raise IntegracionNegocioError(
                f"Tercero con NIT {nit} no existe",
                code="INTEGRACION_TERCERO",
            )
        return int(tercero.id)
    return None


def resolver_tercero_documento_entrada(
    raw: dict[str, Any],
    *,
    db_alias: str,
) -> int | None:
    """
    Id interno, { nit } en tercero, o tercero_nit / tercero_identificacion.
    """
    tercero_id = resolver_tercero_id(raw, db_alias=db_alias)
    if tercero_id is not None:
        return tercero_id
    nit = raw.get("tercero_identificacion") or raw.get("tercero_nit")
    if nit is None or not str(nit).strip():
        return None
    nit_txt = str(nit).strip()
    tercero = Tercero.objects.using(db_alias).filter(identificacion=nit_txt).first()
    if tercero is None:
        raise IntegracionNegocioError(
            f"Tercero con identificación {nit} no existe",
            code="INTEGRACION_TERCERO",
        )
    return int(tercero.id)


def _clave_texto_catalogo(valor: Any) -> str:
    texto = " ".join(str(valor or "").strip().split()).casefold()
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _buscar_vendedor_por_texto(texto: str, *, db_alias: str) -> Vendedores | None:
    limpio = " ".join(str(texto or "").strip().split())
    if not limpio:
        return None
    qs = Vendedores.objects.using(db_alias).filter(activo=True)
    v = qs.filter(identificacion__iexact=limpio).first()
    if v is not None:
        return v
    v = qs.filter(nombre__iexact=limpio).first()
    if v is not None:
        return v
    v = qs.filter(codigo_externo__iexact=limpio).first()
    if v is not None:
        return v
    clave = _clave_texto_catalogo(limpio)
    coincidencias: list[Vendedores] = []
    for candidato in qs:
        for campo in ("nombre", "identificacion", "codigo_externo"):
            val = getattr(candidato, campo, None)
            if val and _clave_texto_catalogo(val) == clave:
                coincidencias.append(candidato)
                break
    if len(coincidencias) == 1:
        return coincidencias[0]
    if len(coincidencias) > 1:
        raise IntegracionNegocioError(
            (
                f"Varios vendedores coinciden con «{limpio}»; "
                "use vendedor_identificacion o el id interno."
            ),
            code="INTEGRACION_VENDEDOR",
        )
    return None


def _validar_vendedor_id_en_tenant(vendedor_id: int, *, db_alias: str) -> int:
    vendedor = (
        Vendedores.objects.using(db_alias)
        .filter(pk=vendedor_id, activo=True)
        .only("id")
        .first()
    )
    if vendedor is None:
        raise IntegracionNegocioError(
            (
                f"Vendedor id={vendedor_id} no existe o está inactivo. "
                "Use vendedor_identificacion, vendedor_nombre o vendedor_codigo."
            ),
            code="INTEGRACION_VENDEDOR",
        )
    return int(vendedor.id)


def resolver_vendedor_documento_entrada(
    raw: dict[str, Any],
    *,
    db_alias: str,
) -> int | None:
    vend_raw = raw.get("vendedor")
    if vend_raw is not None:
        if isinstance(vend_raw, int):
            return _validar_vendedor_id_en_tenant(vend_raw, db_alias=db_alias)
        if isinstance(vend_raw, str) and vend_raw.strip().isdigit():
            return _validar_vendedor_id_en_tenant(int(vend_raw), db_alias=db_alias)
        if isinstance(vend_raw, str):
            encontrado = _buscar_vendedor_por_texto(vend_raw, db_alias=db_alias)
            if encontrado is not None:
                return int(encontrado.id)
            raise IntegracionNegocioError(
                f"Vendedor no encontrado: «{vend_raw.strip()}»",
                code="INTEGRACION_VENDEDOR",
            )
        if isinstance(vend_raw, dict):
            for clave in (
                "identificacion",
                "nit",
                "nombre",
                "codigo_externo",
                "codigo",
            ):
                if vend_raw.get(clave) not in (None, ""):
                    texto = str(vend_raw[clave]).strip()
                    if clave in ("identificacion", "nit") and texto.isdigit():
                        v = (
                            Vendedores.objects.using(db_alias)
                            .filter(identificacion__iexact=texto, activo=True)
                            .first()
                        )
                        if v is not None:
                            return int(v.id)
                    encontrado = _buscar_vendedor_por_texto(texto, db_alias=db_alias)
                    if encontrado is not None:
                        return int(encontrado.id)
            raise IntegracionNegocioError(
                "Vendedor no encontrado para el objeto vendedor enviado",
                code="INTEGRACION_VENDEDOR",
            )

    for campo in ("vendedor_identificacion", "vendedor_nit"):
        val = raw.get(campo)
        if val not in (None, ""):
            texto = str(val).strip()
            v = (
                Vendedores.objects.using(db_alias)
                .filter(identificacion__iexact=texto, activo=True)
                .first()
            )
            if v is None:
                raise IntegracionNegocioError(
                    f"Vendedor con identificación {texto} no existe",
                    code="INTEGRACION_VENDEDOR",
                )
            return int(v.id)

    nombre = raw.get("vendedor_nombre")
    if nombre not in (None, ""):
        encontrado = _buscar_vendedor_por_texto(str(nombre), db_alias=db_alias)
        if encontrado is None:
            raise IntegracionNegocioError(
                f"Vendedor no encontrado por nombre: «{nombre}»",
                code="INTEGRACION_VENDEDOR",
            )
        return int(encontrado.id)

    codigo = raw.get("vendedor_codigo") or raw.get("vendedor_codigo_externo")
    if codigo not in (None, ""):
        encontrado = _buscar_vendedor_por_texto(str(codigo), db_alias=db_alias)
        if encontrado is None:
            raise IntegracionNegocioError(
                f"Vendedor no encontrado por código: «{codigo}»",
                code="INTEGRACION_VENDEDOR",
            )
        return int(encontrado.id)

    return None


def _limpiar_claves_pasarela_cabecera(cabecera: dict[str, Any]) -> None:
    for clave in (
        "tercero_nit",
        "tercero_identificacion",
        "vendedor_nit",
        "vendedor_identificacion",
        "vendedor_nombre",
        "vendedor_codigo",
        "vendedor_codigo_externo",
        "tipo_documento",
        "numero",
    ):
        cabecera.pop(clave, None)


def lista_items_raw(raw: dict[str, Any]) -> list[dict[str, Any]]:
    items = raw.get("items") if es_payload_api_documento(raw) else None
    if items is None:
        items = raw.get("documento_items")
    if items is None or not isinstance(items, list) or not items:
        raise IntegracionNegocioError("Falta items / documento_items")
    return items


def preparar_cabecera_documento(  # pylint: disable=too-many-arguments
    raw: dict[str, Any],
    *,
    db_alias: str,
    client_id: str,
    llave_idempotencia: str,
    indice: int,
    prefijo_bodega: str,
) -> dict[str, Any]:
    tipo_id = resolver_tipo_documento_id(raw, db_alias=db_alias)
    tipo = TipoDocumento.objects.using(db_alias).get(pk=tipo_id)

    if es_payload_api_documento(raw):
        cabecera = {
            k: v for k, v in raw.items() if k not in ("items", "documento_items")
        }
        cabecera["tipo_de_documento"] = tipo_id
    else:
        if not raw.get("tipo_documento"):
            raise IntegracionNegocioError("Falta tipo_documento")
        if raw.get("numero") is None:
            raise IntegracionNegocioError("Falta numero")
        if not raw.get("fecha"):
            raise IntegracionNegocioError("Falta fecha")
        prefijo_raw = raw.get("prefijo")
        if prefijo_raw is not None and not str(prefijo_raw).strip():
            prefijo_raw = None
        cabecera = {
            "tipo_de_documento": tipo_id,
            "prefijo": str(prefijo_raw or prefijo_bodega).strip(),
            "numero_documento": int(raw["numero"]),
            "fecha": str(raw["fecha"]),
            "observaciones": (raw.get("observaciones") or "")[:500],
        }
        forma_id = raw.get("forma_de_pago")
        if forma_id is not None:
            cabecera["forma_de_pago"] = int(forma_id)

    tercero_id = resolver_tercero_documento_entrada(raw, db_alias=db_alias)
    if tercero_id is not None:
        cabecera["tercero"] = tercero_id

    vendedor_id = resolver_vendedor_documento_entrada(raw, db_alias=db_alias)
    if vendedor_id is not None:
        cabecera["vendedor"] = vendedor_id
    elif tipo.cab_req_vendedor == 1:
        raise IntegracionNegocioError(
            (
                "Falta vendedor y el tipo de documento lo exige. "
                "Envíe vendedor_identificacion, vendedor_nombre (exacto, sin "
                "importar mayúsculas), vendedor_codigo o id numérico."
            ),
            code="INTEGRACION_VENDEDOR",
        )

    _limpiar_claves_pasarela_cabecera(cabecera)

    if not cabecera.get("documento_externo"):
        cabecera["documento_externo"] = documento_externo_ref(
            client_id,
            llave_idempotencia,
            indice,
        )
    if tipo.es_documento_electronico and not cabecera.get("info_electronica"):
        cabecera["info_electronica"] = {
            "tipo_operacion_dian": DEFAULT_TIPO_OPERACION_DIAN_ID,
        }
    return cabecera


def _tipo_usa_costo_compra(codigo_tipo: str) -> bool:
    cod = str(codigo_tipo or "").strip().upper()
    return cod in ("FC", "FCP", "NDC", "NCP") or cod.startswith("FC")


def _mapa_claves_item(item_raw: dict[str, Any]) -> dict[str, Any]:
    """Claves de ítem sin distinguir mayúsculas (Costo_unitario → costo_unitario)."""
    canon: dict[str, Any] = {}
    for clave, valor in item_raw.items():
        norm = str(clave).strip().lower().replace("-", "_")
        if norm in (
            "producto",
            "producto_codigo",
            "codigo_externo",
            "cantidad",
            "precio_unitario",
            "costo_unitario",
            "bodega",
            "observaciones",
            "observacion",
            "centro_costo",
            "porcentaje_iva",
            "documento",
        ):
            canon[norm] = valor
        else:
            canon.setdefault(clave, valor)
    return canon


def _resolver_producto_item_id(valor: Any, *, db_alias: str) -> int:
    if valor in (None, ""):
        raise IntegracionNegocioError(
            "Ítem sin producto ni producto_codigo",
            code="INTEGRACION_ITEM",
        )
    texto = str(valor).strip()
    if texto.isdigit():
        pk = int(texto)
        if Producto.objects.using(db_alias).filter(pk=pk, activo=True).exists():
            return pk
    producto = (
        Producto.objects.using(db_alias).filter(codigo=texto, activo=True).first()
    )
    if producto is not None:
        return int(producto.id)
    raise IntegracionNegocioError(
        (
            f"Producto no encontrado: «{texto}». "
            "Use el id numérico o el código exacto del catálogo."
        ),
        code="INTEGRACION_PRODUCTO",
    )


def preparar_item_documento(  # pylint: disable=too-many-branches
    item_raw: dict[str, Any],
    *,
    documento_id: int,
    bodega_id: int,
    db_alias: str,
    codigo_tipo_documento: str = "",
) -> dict[str, Any]:
    item = _mapa_claves_item(item_raw)
    if item.get("documento") is None:
        payload: dict[str, Any] = {"documento": documento_id}
    else:
        payload = dict(item)
        payload["documento"] = documento_id

    if payload.get("bodega") in (None, ""):
        payload["bodega"] = bodega_id

    codigo_prod = item.get("producto_codigo") or item.get("codigo_externo")
    producto_val = item.get("producto")
    if producto_val in (None, "") and codigo_prod:
        producto_val = codigo_prod
    payload["producto"] = _resolver_producto_item_id(producto_val, db_alias=db_alias)

    if "cantidad" in item:
        payload["cantidad"] = str(Decimal(str(item.get("cantidad", 0))))
    if "precio_unitario" in item:
        payload["precio_unitario"] = str(Decimal(str(item.get("precio_unitario", 0))))
    es_compra = _tipo_usa_costo_compra(codigo_tipo_documento)
    costo = item.get("costo_unitario")
    if costo not in (None, ""):
        payload["costo_unitario"] = str(Decimal(str(costo)))
    elif es_compra and item.get("precio_unitario") not in (None, ""):
        payload["costo_unitario"] = str(Decimal(str(item.get("precio_unitario", 0))))
    if item.get("precio_unitario") in (None, "") and costo not in (None, ""):
        if not es_compra:
            payload["precio_unitario"] = str(Decimal(str(costo)))
    if item.get("observaciones") and not payload.get("observacion"):
        payload["observacion"] = str(item["observaciones"])[:250]
    if item.get("centro_costo") is not None:
        payload["centro_costo"] = item["centro_costo"]
    if item.get("porcentaje_iva") is not None:
        payload["porcentaje_iva"] = item["porcentaje_iva"]
    return payload
