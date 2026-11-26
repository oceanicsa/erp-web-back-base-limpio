"""
Armado de contexto JSON y líneas fijas para contabilización IA inventario.
"""

# pylint: disable=protected-access

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas import (
    generar_lineas_fijas_ia_desde_contexto,
    validar_motor_inventario_fijas_ia,
)
from ewoa.contabilidad.services.contabilidad_ia_operacion import (
    resolver_operacion_contabilidad_ia,
)
from ewoa.contabilidad.services.motor_reglas_contables import (
    contexto_motor_inventario,
    tipo_inventario_reglas_v1,
)
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
    ContextoMotorInventario,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.inventory.models.documentos import Documento


def _documento_usa_preparar_af_ia(documento: Documento) -> bool:
    """
    Documentos con líneas AF en flujo IA (solo AF o mixto con productos).
    """
    if documento.es_detalle_gasto:
        return False
    return ActivoFijoDocumento.objects.filter(documento=documento).exists()


def _items_activo_fijo_json(ctx: ContextoMotorInventario) -> list[dict[str, Any]]:
    filas: list[dict[str, Any]] = []
    for param in ctx.params_af or []:
        linea = param.linea_af
        activo = getattr(linea, "activo_fijo", None)
        tipo = getattr(activo, "regla_depreciacion", None) if activo else None
        filas.append(
            {
                "id": linea.pk,
                "nombre": str(getattr(activo, "descripcion", "") or ""),
                "categoria": str(getattr(tipo, "descripcion", "") or ""),
                "tipo_item": "activo_fijo",
                "tipo_inventario": "",
                "base": int(normalizar_entero(param.base)),
                "posible_activo": True,
            }
        )
    return filas


def preparar_paquete_ia(documento: Documento) -> tuple[ContextoMotorInventario, str]:
    ctx = contexto_motor_inventario.preparar_contexto(
        documento,
        ia_gasto=documento.es_detalle_gasto,
        ia_af=_documento_usa_preparar_af_ia(documento),
    )
    validar_motor_inventario_fijas_ia(ctx)
    operacion = resolver_operacion_contabilidad_ia(ctx)
    return ctx, operacion


def _tipo_item_label(item) -> str:
    producto = getattr(item, "producto", None)
    if producto is None:
        return "producto"
    if getattr(producto, "es_servicio", False):
        return "servicio"
    return "producto"


def _tipo_inventario_slug(item) -> str:
    producto = getattr(item, "producto", None)
    tipo_inv = getattr(producto, "tipo_inventario", None) if producto else None
    if tipo_inv is None:
        return ""
    return str(getattr(tipo_inv, "descripcion", "") or "").strip().lower()


def _costo_item_venta_ia(
    documento: Documento,
    item,
    param,
) -> tuple[bool, int]:
    if param is None or not getattr(param, "aplica_inventario_costo", False):
        return False, 0
    costo = (
        tipo_inventario_reglas_v1._costo_movimiento(  # pylint: disable=protected-access
            item,
            documento,
        )
    )
    valor = int(normalizar_entero(costo))
    return valor > 0, valor


def _cc_por_defecto(documento: Documento, ctx: ContextoMotorInventario) -> str:
    tercero = getattr(documento, "tercero", None)
    if tercero and getattr(tercero, "centro_costo_id", None):
        return str(tercero.centro_costo.descripcion)
    usuario = getattr(documento, "usuario", None)
    bodega = getattr(usuario, "bodega", None) if usuario else None
    cc = getattr(bodega, "centro_costo", None) if bodega else None
    if cc is not None:
        return str(cc.descripcion or cc.pk)
    return ""


def construir_contexto_json(  # pylint: disable=too-many-locals
    documento: Documento,
    ctx: ContextoMotorInventario,
    operacion: str,
) -> dict[str, Any]:
    tipo = documento.tipo_de_documento
    tercero = getattr(documento, "tercero", None)
    items_json: list[dict[str, Any]] = []
    if ctx.es_modo_gasto:
        for param in ctx.params_gastos or []:
            linea = param.linea
            gasto = getattr(linea, "gasto", None)
            categoria = getattr(gasto, "categoria", None) if gasto else None
            items_json.append(
                {
                    "id": linea.pk,
                    "nombre": str(getattr(gasto, "nombre", "") or ""),
                    "categoria": str(getattr(categoria, "descripcion", "") or ""),
                    "tipo_item": "gasto",
                    "tipo_inventario": "",
                    "base": int(normalizar_entero(linea.valor_base or 0)),
                    "posible_activo": False,
                }
            )
    else:
        params_map = {p.item.pk: p for p in (ctx.params_items or [])}
        for item in ctx.items:
            valor_base = (
                tipo_inventario_reglas_v1._valor_base_item
            )  # pylint: disable=protected-access
            base = valor_base(item)
            param = params_map.get(item.pk)
            req_costo, valor_costo = _costo_item_venta_ia(documento, item, param)
            items_json.append(
                {
                    "id": item.pk,
                    "nombre": str(getattr(item.producto, "descripcion", "") or ""),
                    "categoria": str(
                        getattr(
                            getattr(item.producto, "categoria", None),
                            "descripcion",
                            "",
                        )
                        or ""
                    ),
                    "tipo_item": _tipo_item_label(item),
                    "tipo_inventario": _tipo_inventario_slug(item),
                    "base": int(normalizar_entero(base)),
                    "requiere_costo": req_costo,
                    "valor_costo": valor_costo,
                    "posible_activo": False,
                }
            )
        items_json.extend(_items_activo_fijo_json(ctx))
    requiere_costo = operacion == "venta" and any(
        item.get("requiere_costo") for item in items_json
    )
    return {
        "documento": {
            "tipo": getattr(tipo, "codigo", ""),
            "numero": f"{documento.prefijo or ''}{documento.numero_documento or ''}",
            "fecha": str(documento.fecha),
            "total": int(normalizar_entero(ctx.total_documento)),
        },
        "operacion": operacion,
        "empresa": {"regimen": "", "agente_retencion": bool(ctx.retenciones)},
        "tercero": {
            "nit": str(getattr(tercero, "nit", "") or ""),
            "tipo": "juridica",
            "responsable_iva": True,
            "declarante": True,
            "autorretenedor": False,
            "gran_contribuyente": False,
        },
        "forma_pago": {
            "id": documento.forma_de_pago_id,
            "nombre": str(getattr(documento.forma_de_pago, "descripcion", "") or ""),
        },
        "cc_por_defecto": _cc_por_defecto(documento, ctx),
        "requiere_costo": requiere_costo,
        "items": items_json,
    }


def normalizar_entero(valor: Decimal | float | int) -> int:
    return int(Decimal(str(valor or 0)).quantize(Decimal("1")))


def _origen_linea_fija(linea: LineaAsientoPropuesta) -> str:
    regla = linea.regla_motor or {}
    capa = str(regla.get("capa") or "")
    if capa == "forma_pago":
        return "forma_pago"
    if capa == "retencion":
        return "motor_fiscal"
    if capa in {"tipo_inventario", "gasto"}:
        sub = str(regla.get("subcapa") or "")
        if sub in {"iva", "inc"}:
            return "regla_impuesto"
    if capa == "activo_fijo":
        sub = str(regla.get("subcapa") or "")
        if sub == "iva_af":
            return "regla_impuesto"
    return "motor_fiscal"


def lineas_fijas_a_json(
    lineas: list[LineaAsientoPropuesta],
    cuentas: dict[int, PlanDeCuentas],
) -> list[dict[str, Any]]:
    salida: list[dict[str, Any]] = []
    for linea in lineas:
        cuenta = cuentas.get(linea.cuenta_contable_id)
        if cuenta is None:
            continue
        naturaleza = "D" if linea.debito_credito == DebitoCreditoChoices.DEBITO else "C"
        fila: dict[str, Any] = {
            "cuenta": cuenta.cuenta_contable,
            "naturaleza": naturaleza,
            "valor": normalizar_entero(linea.valor_movimiento),
            "origen": _origen_linea_fija(linea),
        }
        regla = linea.regla_motor or {}
        if regla.get("tipo_ret"):
            fila["concepto"] = str(regla.get("tipo_ret"))
        salida.append(fila)
    return salida


def cargar_cuentas_lineas(
    lineas: list[LineaAsientoPropuesta],
) -> dict[int, PlanDeCuentas]:
    ids = {ln.cuenta_contable_id for ln in lineas}
    if not ids:
        return {}
    filas = PlanDeCuentas.objects.filter(pk__in=ids)
    return {c.pk: c for c in filas}


def generar_lineas_fijas(documento: Documento, ctx: ContextoMotorInventario):
    return generar_lineas_fijas_ia_desde_contexto(ctx)


def serializar_bloque(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
