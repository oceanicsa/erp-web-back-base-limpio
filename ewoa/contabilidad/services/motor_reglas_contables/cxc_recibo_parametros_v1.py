"""
Resolución de cuentas PUC para recibos de caja CxC (descuentos, retenciones, conceptos).
"""

# pylint: disable=protected-access

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    clase_documento_cuenta_tipo_inventario,
)
from ewoa.contabilidad.services.motor_reglas_contables import tipo_inventario_reglas_v1
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    etiqueta_producto_item,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    _construir_plan_rf_grupos,
    _resolver_cuenta_ri_global,
)
from ewoa.inventory.models.documentos import Documento, DocumentoItem


def _registro_ti_factura(documento: Documento) -> TipoInventarioCuentaContable:
    item = (
        DocumentoItem.objects.filter(documento=documento)
        .select_related("producto__tipo_inventario", "documento__tipo_de_documento")
        .order_by("numero_item")
        .first()
    )
    if item is None or item.producto_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"La factura {etiqueta_documento(documento)} no tiene ítems "
                "de producto para resolver cuentas de descuento o retención."
            ),
        )
    tipo_doc = documento.tipo_de_documento
    if tipo_doc is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_035",
            f"La factura {etiqueta_documento(documento)} no tiene tipo de documento.",
        )
    registro = (
        TipoInventarioCuentaContable.objects.filter(
            tipo_inventario_id=item.producto.tipo_inventario_id,
            clase_documento=int(tipo_doc.clase_documento),
        )
        .select_related(
            "cuenta_contable_descuentos",
            "cuenta_contable_devoluciones_descuentos",
        )
        .first()
    )
    if registro is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"La factura {etiqueta_documento(documento)} no tiene parametrización "
                "de tipo de inventario para descuentos. Revise Contabilidad → "
                "Parámetros → Tipos de inventario."
            ),
        )
    return registro


def _cuenta_devoluciones_nc_item(documento: Documento, item: DocumentoItem) -> int:
    tipo_doc = documento.tipo_de_documento
    if tipo_doc is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_035",
            f"La factura {etiqueta_documento(documento)} no tiene tipo de documento.",
        )
    clase_doc = int(tipo_doc.clase_documento)
    ctx_min = type(
        "Ctx",
        (),
        {
            "documento": documento,
            "clase_documento": clase_doc,
            "clase_cuenta_ti": clase_documento_cuenta_tipo_inventario(clase_doc),
        },
    )()
    registro = tipo_inventario_reglas_v1._resolver_registro_tipo_inventario(
        ctx_min, item
    )
    tarifa_row = tipo_inventario_reglas_v1._resolver_tarifa_row(registro, item)
    cuenta = tipo_inventario_reglas_v1.cuenta_devoluciones_por_tarifa(
        registro,
        tarifa_row,
        clase_documento=clase_doc,
    )
    if cuenta is None:
        cuenta = registro.cuenta_contable_devoluciones_descuentos
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"En {etiqueta_producto_item(item)} no hay cuenta de devoluciones "
                f"para nota crédito CxC (tarifa IVA del ítem)."
            ),
        )
    return int(cuenta.pk)


def resolver_cuenta_devoluciones_nc(documento: Documento) -> int:
    item = (
        DocumentoItem.objects.filter(documento=documento)
        .select_related("producto", "impuesto_iva", "documento__tipo_de_documento")
        .order_by("numero_item")
        .first()
    )
    if item is None or item.producto_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"La factura {etiqueta_documento(documento)} no tiene ítems "
                "de producto para resolver devoluciones en nota crédito CxC."
            ),
        )
    return _cuenta_devoluciones_nc_item(documento, item)


def acumular_devoluciones_nc_documento(
    documento: Documento,
    monto: Decimal,
    dest: dict[int, Decimal],
) -> None:
    """
    Distribuye el monto NC entre cuentas de devolución según IVA de cada ítem.
    """
    if monto <= 0:
        return
    items = list(
        DocumentoItem.objects.filter(documento=documento)
        .select_related(
            "producto__tipo_inventario",
            "impuesto_iva",
            "documento__tipo_de_documento",
        )
        .order_by("numero_item")
    )
    partes: list[tuple[int, Decimal]] = []
    for item in items:
        if item.producto_id is None:
            continue
        peso = tipo_inventario_reglas_v1._valor_base_item(item) + Decimal(
            item.tot_valor_iva or 0
        )
        if peso <= 0:
            continue
        partes.append((_cuenta_devoluciones_nc_item(documento, item), peso))
    if not partes:
        dest[resolver_cuenta_devoluciones_nc(documento)] += monto
        return
    total_peso = sum(peso for _, peso in partes)
    restante = monto
    for indice, (cuenta_id, peso) in enumerate(partes):
        if indice == len(partes) - 1:
            parte = restante
        else:
            parte = (monto * peso / total_peso).quantize(Decimal("0.01"))
            restante -= parte
        dest[cuenta_id] = dest.get(cuenta_id, Decimal("0")) + parte


def resolver_cuenta_ingreso_nd(documento: Documento) -> int:
    item = (
        DocumentoItem.objects.filter(documento=documento)
        .select_related("producto", "impuesto_iva", "documento__tipo_de_documento")
        .order_by("numero_item")
        .first()
    )
    if item is None or item.producto_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"La factura {etiqueta_documento(documento)} no tiene ítems para "
                "resolver ingreso en nota débito CxC."
            ),
        )
    clase_doc = int(documento.tipo_de_documento.clase_documento)
    ctx_min = type(
        "Ctx",
        (),
        {
            "documento": documento,
            "clase_documento": clase_doc,
            "clase_cuenta_ti": clase_documento_cuenta_tipo_inventario(clase_doc),
        },
    )()
    registro = tipo_inventario_reglas_v1._resolver_registro_tipo_inventario(
        ctx_min, item
    )
    tarifa_row = tipo_inventario_reglas_v1._resolver_tarifa_row(registro, item)
    cuenta_id = tarifa_row.cuenta_contable_proceso_id
    if cuenta_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"En {etiqueta_producto_item(item)} no hay cuenta de ingreso/proceso "
                "para nota débito CxC."
            ),
        )
    return int(cuenta_id)


def resolver_cuenta_descuento_pago(documento: Documento) -> int:
    registro = _registro_ti_factura(documento)
    cuenta = (
        registro.cuenta_contable_descuentos
        or registro.cuenta_contable_devoluciones_descuentos
    )
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_047",
            (
                f"La factura {etiqueta_documento(documento)} no tiene cuenta de "
                "descuentos en su parametrización de inventario."
            ),
        )
    return int(cuenta.pk)


def acumular_retenciones_pago_factura(
    documento: Documento,
    *,
    valor_retefuente: Decimal,
    valor_reteica: Decimal,
    destino: dict[int, Decimal],
) -> None:
    tercero = documento.tercero
    if tercero is None and (valor_retefuente > 0 or valor_reteica > 0):
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_013",
            (
                f"La factura {etiqueta_documento(documento)} tiene retenciones en el "
                "recibo pero no tiene tercero."
            ),
        )
    es_declarante = bool(getattr(tercero, "es_declarante", False))
    items = list(
        DocumentoItem.objects.filter(documento=documento).select_related("producto")
    )
    tipo_doc = documento.tipo_de_documento
    if tipo_doc is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_035",
            f"La factura {etiqueta_documento(documento)} no tiene tipo de documento.",
        )
    clase_documento = int(tipo_doc.clase_documento)
    param_dominante: Any = None

    if valor_retefuente > 0:
        plan_rf, param_dominante, _ = _construir_plan_rf_grupos(
            items=items,
            clase_documento=clase_documento,
            es_declarante=es_declarante,
            valor_rf=valor_retefuente,
        )
        for fila in plan_rf:
            destino[fila.cuenta_id] += fila.valor

    if valor_reteica > 0:
        cuenta_ri_id, _ = _resolver_cuenta_ri_global(
            clase_documento=clase_documento,
            es_declarante=es_declarante,
            param_fallback=param_dominante,
        )
        if cuenta_ri_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    f"La factura {etiqueta_documento(documento)} tiene reteICA en el "
                    "recibo pero no hay cuenta global ni de grupo configurada."
                ),
            )
        destino[int(cuenta_ri_id)] += valor_reteica


def obtener_cuenta_ajuste_al_peso_cxc() -> int:
    registro = ConfigConceptosVentaEmpresa.objects.filter(registro_unico=True).first()
    cuenta = getattr(registro, "cuenta_ajuste_al_peso", None) if registro else None
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_048",
            (
                "Falta la cuenta de ajuste al peso en Contabilidad → Parámetros → "
                "Conceptos de venta (cartera / recibos)."
            ),
        )
    return int(cuenta.pk)


def obtener_cuenta_anticipo_cliente_cxc() -> int:
    registro = ConfigConceptosVentaEmpresa.objects.filter(registro_unico=True).first()
    cuenta = getattr(registro, "cuenta_anticipo_cliente", None) if registro else None
    if cuenta is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_049",
            (
                "Falta la cuenta de anticipos de clientes en Contabilidad → "
                "Parámetros → Conceptos de venta (cartera / recibos)."
            ),
        )
    return int(cuenta.pk)


def acumular_conceptos_detalle_recibo(  # pylint: disable=too-many-arguments
    documento: Documento,
    *,
    valor_descuento: Decimal,
    valor_retefuente: Decimal,
    valor_reteica: Decimal,
    descuentos: dict[int, Decimal],
    retenciones: dict[int, Decimal],
) -> None:
    if valor_descuento > 0:
        cuenta_id = resolver_cuenta_descuento_pago(documento)
        descuentos[cuenta_id] += valor_descuento
    if valor_retefuente > 0 or valor_reteica > 0:
        acumular_retenciones_pago_factura(
            documento,
            valor_retefuente=valor_retefuente,
            valor_reteica=valor_reteica,
            destino=retenciones,
        )
