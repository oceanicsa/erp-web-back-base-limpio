"""
Extracción de ítems (InvoiceLine) desde XML UBL DIAN.

Reutiliza helpers de ``xml_cabecera`` para AttachedDocument / Invoice embebido.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from ewoa.inventory.utils.xml_cabecera import (
    _buscar_attached_document,
    _buscar_invoice,
    _buscar_nodo_por_clave,
    _buscar_subdict_por_clave,
    _buscar_valor_por_clave,
    _extraer_invoice_desde_attached,
    _nombre_local,
    _obtener_valor_texto,
)


def obtener_nodo_invoice(data_dict: dict) -> Optional[dict]:
    """
    Obtiene el nodo Invoice UBL (AttachedDocument+CDATA o Invoice suelto).
    """
    if not data_dict or not isinstance(data_dict, dict):
        return None

    attached = _buscar_attached_document(data_dict)
    if attached:
        invoice_embebido = _extraer_invoice_desde_attached(attached)
        if invoice_embebido:
            return invoice_embebido

    return _buscar_invoice(data_dict)


def _a_lista(nodo) -> list:
    if nodo is None:
        return []
    if isinstance(nodo, list):
        return nodo
    return [nodo]


def _a_decimal(valor: Any) -> Optional[str]:
    """Normaliza a string decimal sin ceros sobrantes (None si vacío/inválido)."""
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        d = Decimal(texto).normalize()
        # Evitar notación científica (ej. 0E-7)
        s = format(d, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s or "0"
    except (InvalidOperation, ValueError):
        return None


def _obtener_atributo_unit_code(nodo) -> str:
    if isinstance(nodo, dict):
        for key in ("@unitCode", "unitCode"):
            if key in nodo and nodo[key] not in (None, ""):
                return str(nodo[key]).strip()
    return ""


def _extraer_impuestos_linea(linea: dict) -> List[Dict[str, Any]]:
    impuestos: List[Dict[str, Any]] = []
    tax_total = _buscar_nodo_por_clave(linea, ("cac:TaxTotal",), "TaxTotal")
    for total in _a_lista(tax_total):
        if not isinstance(total, dict):
            continue
        subtotales = _buscar_nodo_por_clave(total, ("cac:TaxSubtotal",), "TaxSubtotal")
        for sub in _a_lista(subtotales):
            if not isinstance(sub, dict):
                continue
            category = _buscar_subdict_por_clave(
                sub, ("cac:TaxCategory",), "TaxCategory"
            )
            scheme = None
            porcentaje = ""
            if category:
                porcentaje = (
                    _buscar_valor_por_clave(category, ("cbc:Percent",), "Percent") or ""
                )
                scheme = _buscar_subdict_por_clave(
                    category, ("cac:TaxScheme",), "TaxScheme"
                )
            codigo = ""
            nombre = ""
            if scheme:
                codigo = _buscar_valor_por_clave(scheme, ("cbc:ID",), "ID") or ""
                nombre = _buscar_valor_por_clave(scheme, ("cbc:Name",), "Name") or ""
            impuestos.append(
                {
                    "codigo": codigo,
                    "nombre": nombre,
                    "porcentaje": _a_decimal(porcentaje) or "",
                    "base": _a_decimal(
                        _buscar_valor_por_clave(
                            sub, ("cbc:TaxableAmount",), "TaxableAmount"
                        )
                    )
                    or "",
                    "valor": _a_decimal(
                        _buscar_valor_por_clave(sub, ("cbc:TaxAmount",), "TaxAmount")
                    )
                    or "",
                }
            )
    return impuestos


def _extraer_descuento_linea(linea: dict) -> Optional[str]:
    """Suma AllowanceCharge con ChargeIndicator=false (descuento)."""
    nodo = _buscar_nodo_por_clave(linea, ("cac:AllowanceCharge",), "AllowanceCharge")
    total = Decimal("0")
    encontrado = False
    for cargo in _a_lista(nodo):
        if not isinstance(cargo, dict):
            continue
        indicator = (
            _buscar_valor_por_clave(cargo, ("cbc:ChargeIndicator",), "ChargeIndicator")
            or ""
        ).lower()
        if indicator not in ("false", "0", ""):
            continue
        amount = _buscar_valor_por_clave(cargo, ("cbc:Amount",), "Amount")
        amount_norm = _a_decimal(amount)
        if not amount_norm:
            continue
        try:
            total += Decimal(amount_norm)
            encontrado = True
        except (InvalidOperation, ValueError):
            continue
    if not encontrado:
        return None
    return _a_decimal(str(total))


def _obtener_descripcion_item(descripcion: str) -> str:
    """Homologa ``obtener_descripcion_producto_xml`` del proyecto legacy."""
    try:
        return (descripcion or "").replace("'", " ").strip()
    except Exception:
        return "Descripcion no procesada correctamente"


def _normalizar_codigo_proveedor_legacy(codigo: str) -> str:
    """
    Normalización del código cuando solo hay SellersItemIdentification
    (rama ``else`` de legacy sin ``usar_seller_code``).
    """
    if not codigo:
        return ""
    codigo = str(codigo).strip().replace("-", "")
    caracteres_max = 9
    if len(codigo) > caracteres_max:
        codigo = codigo.lstrip("0")
    return codigo[:caracteres_max]


def _extraer_codigo_standard(item: dict) -> str:
    """``_get_standard_item_identification`` legacy."""
    standard = _buscar_subdict_por_clave(
        item, ("cac:StandardItemIdentification",), "StandardItemIdentification"
    )
    if not standard:
        return ""
    codigo = _buscar_valor_por_clave(standard, ("cbc:ID",), "ID")
    return (codigo or "").strip()


def _extraer_codigo_sellers_fallback(item: dict) -> str:
    """Fallback legacy cuando no hay StandardItemIdentification."""
    sellers = _buscar_subdict_por_clave(
        item, ("cac:SellersItemIdentification",), "SellersItemIdentification"
    )
    codigo = ""
    if sellers:
        codigo = _buscar_valor_por_clave(sellers, ("cbc:ID",), "ID") or ""
    codigo = (codigo or "").strip()
    if not codigo:
        # Sin código real: vacío (no inventar "00" — evita mapeos basura).
        return ""
    return _normalizar_codigo_proveedor_legacy(codigo)


def _extraer_codigo_item(item: dict) -> str:
    """
    Código del proveedor en la línea XML.

    Alineado con legacy **sin** ``usar_seller_code``:
    1) StandardItemIdentification
    2) AdditionalItemIdentification
    3) SellersItemIdentification solo como último recurso (con normalización legacy)
    """
    codigo = _extraer_codigo_standard(item)
    if codigo:
        return codigo

    additional = _buscar_nodo_por_clave(
        item, ("cac:AdditionalItemIdentification",), "AdditionalItemIdentification"
    )
    for add in _a_lista(additional):
        if not isinstance(add, dict):
            continue
        codigo = _buscar_valor_por_clave(add, ("cbc:ID",), "ID")
        if codigo:
            return codigo.strip()

    return _extraer_codigo_sellers_fallback(item)


def _buscar_nodo_documento_ubl(data_dict: dict, sufijo: str) -> Optional[dict]:
    """Busca Invoice, CreditNote o DebitNote (soporta namespace)."""
    if not data_dict or not isinstance(data_dict, dict):
        return None
    for key, value in data_dict.items():
        if key == sufijo or (isinstance(key, str) and key.endswith(sufijo)):
            if isinstance(value, dict):
                return value
            for item in _a_lista(value):
                if isinstance(item, dict):
                    return item
        if isinstance(value, dict):
            encontrado = _buscar_nodo_documento_ubl(value, sufijo)
            if encontrado:
                return encontrado
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    encontrado = _buscar_nodo_documento_ubl(item, sufijo)
                    if encontrado:
                        return encontrado
    return None


def _parsear_linea_documento(
    linea: dict,
    indice: int,
    *,
    cantidad_clave_local: str,
) -> Dict[str, Any]:
    id_linea = _buscar_valor_por_clave(linea, ("cbc:ID",), "ID") or str(indice)

    qty_nodo = _buscar_nodo_por_clave(
        linea, (f"cbc:{cantidad_clave_local}",), cantidad_clave_local
    )
    unidad = _obtener_atributo_unit_code(qty_nodo)
    cantidad = _a_decimal(
        _obtener_valor_texto(qty_nodo) if qty_nodo is not None else None
    )

    valor_linea = _a_decimal(
        _buscar_valor_por_clave(
            linea, ("cbc:LineExtensionAmount",), "LineExtensionAmount"
        )
    )

    price = _buscar_subdict_por_clave(linea, ("cac:Price",), "Price")
    precio_unitario = None
    if price:
        precio_unitario = _a_decimal(
            _buscar_valor_por_clave(price, ("cbc:PriceAmount",), "PriceAmount")
        )
        if not unidad:
            base_qty = _buscar_nodo_por_clave(
                price, ("cbc:BaseQuantity",), "BaseQuantity"
            )
            unidad = _obtener_atributo_unit_code(base_qty)

    item = _buscar_subdict_por_clave(linea, ("cac:Item",), "Item") or {}
    descripcion = ""
    codigo = ""
    if item:
        descripcion = _obtener_descripcion_item(
            _buscar_valor_por_clave(item, ("cbc:Description",), "Description") or ""
        )
        if not descripcion:
            descripcion = _obtener_descripcion_item(
                _buscar_valor_por_clave(item, ("cbc:Name",), "Name") or ""
            )
        codigo = _extraer_codigo_item(item)

    return {
        "linea": int(id_linea) if str(id_linea).isdigit() else indice,
        "codigo_producto_proveedor": codigo,
        "descripcion": descripcion,
        "cantidad": cantidad or "0",
        "precio_unitario": precio_unitario or "0",
        "descuento": _extraer_descuento_linea(linea) or "0",
        "valor_linea": valor_linea or "0",
        "unidad_medida": unidad,
        "impuestos": _extraer_impuestos_linea(linea),
    }


def obtener_items_factura_xml(data_dict: dict) -> List[Dict[str, Any]]:
    """
    Extrae líneas del XML parseado (InvoiceLine, CreditNoteLine, DebitNoteLine).

    Returns:
        Lista de dicts con campos de línea (sin estado de mapeo ERP).
    """
    configuraciones = (
        (obtener_nodo_invoice, "InvoiceLine", "InvoicedQuantity"),
        (
            lambda d: _buscar_nodo_documento_ubl(d, "CreditNote"),
            "CreditNoteLine",
            "CreditedQuantity",
        ),
        (
            lambda d: _buscar_nodo_documento_ubl(d, "DebitNote"),
            "DebitNoteLine",
            "DebitedQuantity",
        ),
    )

    for obtener_nodo, linea_local, cantidad_local in configuraciones:
        documento = obtener_nodo(data_dict)
        if not documento:
            continue

        lineas_nodo = None
        for k, v in documento.items():
            if _nombre_local(k) == linea_local:
                lineas_nodo = v
                break
        if lineas_nodo is None:
            lineas_nodo = _buscar_nodo_por_clave(
                documento, (f"cac:{linea_local}",), linea_local
            )

        if not lineas_nodo:
            continue

        items: List[Dict[str, Any]] = []
        for idx, linea in enumerate(_a_lista(lineas_nodo), start=1):
            if not isinstance(linea, dict):
                continue
            items.append(
                _parsear_linea_documento(
                    linea, idx, cantidad_clave_local=cantidad_local
                )
            )
        if items:
            return items

    return []
